import os

import psycopg
import pytest

import collector
from app import CheapSharkError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def run(sql, params=()):
    """Run one SQL command on the test database."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(sql, params)


def query(sql, params=()):
    """Run one SELECT on the test database and return all rows."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(sql, params).fetchall()


def add_user(username):
    """Create a user straight in the database. Returns the id.

    The collector never logs in, so there is no need to go through the API.
    """
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, 'x') RETURNING id",
            (username,),
        ).fetchone()[0]


def add_games(*game_ids):
    for game_id in game_ids:
        run(
            "INSERT INTO games (id, title) VALUES (%s, %s)",
            (game_id, f"Game {game_id}"),
        )


def follow(user_id, *game_ids):
    """Put games straight in someone's watchlist."""
    for game_id in game_ids:
        run(
            "INSERT INTO watchlist (user_id, game_id) VALUES (%s, %s)",
            (user_id, game_id),
        )


def games_with_prices():
    """How many different games got at least one price saved."""
    return query("SELECT COUNT(DISTINCT game_id) FROM price_history")[0][0]


@pytest.fixture
def fake_cheapshark(monkeypatch):
    """Replace the CheapShark call in collector.py with a fake one.

    Returns a list with one entry per call: the list of ids asked in that call.
    Set `fail_on_call` on the list to make that call number (1, 2, ...) fail.
    """

    class Calls(list):
        fail_on_call = None

    calls = Calls()

    def fake_fetch_json(endpoint, params):
        ids = [int(game_id) for game_id in params["ids"].split(",")]
        calls.append(ids)
        if len(calls) == calls.fail_on_call:
            raise CheapSharkError("Too many requests", status_code=429)
        # One deal per game: store 1, $9.99 (normally $19.99)
        return {
            str(game_id): {
                "info": {"title": f"Game {game_id}"},
                "deals": [
                    {
                        "storeID": "1",
                        "dealID": f"deal-{game_id}",
                        "price": "9.99",
                        "retailPrice": "19.99",
                    }
                ],
            }
            for game_id in ids
        }

    monkeypatch.setattr(collector, "fetch_json", fake_fetch_json)
    return calls


# ---------------------------------------------------------------------------
# Which games are collected
# ---------------------------------------------------------------------------


def test_empty_watchlist_makes_no_call(clear_watchlist, fake_cheapshark):
    # Games exist, but nobody follows any of them
    add_games(1, 2)

    # Runs to the end with no error
    collector.main()

    # CheapShark was never asked, and nothing was saved
    assert fake_cheapshark == []
    assert games_with_prices() == 0


def test_only_followed_games_are_collected(clear_watchlist, fake_cheapshark):
    # Games 1 and 2 exist; only game 1 is in a watchlist
    add_games(1, 2)
    person = add_user("test1")
    follow(person, 1)

    collector.main()

    # Only game 1 was asked
    assert fake_cheapshark == [[1]]


def test_same_game_in_two_lists_is_asked_once(clear_watchlist, fake_cheapshark):
    # A and B both follow game 1
    add_games(1)
    person_a = add_user("test1")
    person_b = add_user("test2")
    follow(person_a, 1)
    follow(person_b, 1)

    collector.main()

    # Game 1 asked one time, not two
    assert fake_cheapshark == [[1]]


# ---------------------------------------------------------------------------
# Batches of 25
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "number_of_games, expected_calls",
    [(1, 1), (25, 1), (26, 2), (50, 2), (100, 4)],
)
def test_games_are_asked_in_batches_of_25(
    clear_watchlist, fake_cheapshark, number_of_games, expected_calls
):
    # One person follows N games (straight in the database, so the
    # 10-per-person limit of the API does not apply here)
    game_ids = list(range(1, number_of_games + 1))
    add_games(*game_ids)
    person = add_user("test1")
    follow(person, *game_ids)

    collector.main()

    # Right number of calls, none with more than 25 ids
    assert len(fake_cheapshark) == expected_calls
    for ids in fake_cheapshark:
        assert len(ids) <= 25

    # Every game asked exactly once, and every game got its price
    all_asked = [game_id for ids in fake_cheapshark for game_id in ids]
    assert sorted(all_asked) == game_ids
    assert games_with_prices() == number_of_games


def test_failed_batch_stops_and_keeps_earlier_prices(clear_watchlist, fake_cheapshark):
    # 60 games = 3 batches (25 + 25 + 10); the 2nd call fails
    game_ids = list(range(1, 61))
    add_games(*game_ids)
    person = add_user("test1")
    follow(person, *game_ids)
    fake_cheapshark.fail_on_call = 2

    # The collector stops with an error (sys.exit)
    with pytest.raises(SystemExit):
        collector.main()

    # It did not try a 3rd call, and the 1st batch is saved
    assert len(fake_cheapshark) == 2
    assert games_with_prices() == 25


def test_collector_saves_the_deal_id(clear_watchlist, fake_cheapshark):
    # One followed game; the fake gives it dealID "deal-1"
    add_games(1)
    person = add_user("test1")
    follow(person, 1)

    collector.main()

    # The dealID is saved with the price (for the buy link)
    assert query("SELECT deal_id FROM price_history WHERE game_id = 1") == [("deal-1",)]
