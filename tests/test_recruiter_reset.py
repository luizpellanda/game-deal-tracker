"""Section 5: every day the recruiter's watchlist goes back to the 8 fixed games.

What these tests expect from seed_recruiter.py:
- RECRUITER_GAMES: a list of 8 tuples (game_id, title, steam_app_id, thumb_url, target_price);
  target_price can be None
- reset_recruiter_watchlist(): puts the recruiter's list back to exactly those 8
  (the recruiter account must already exist: main() runs ensure_recruiter() first)
"""

import os
from decimal import Decimal

import psycopg

import auth
import seed_recruiter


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


def recruiter_id():
    return query(
        "SELECT id FROM users WHERE username = %s", (auth.RECRUITER_USERNAME,)
    )[0][0]


def add_user(username):
    """Create a user straight in the database. Returns the id."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, 'x') RETURNING id",
            (username,),
        ).fetchone()[0]


def add_game(game_id, title="Some game"):
    run(
        "INSERT INTO games (id, title) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING",
        (game_id, title),
    )


def list_of(user_id):
    """{game_id: target_price} of one person's watchlist."""
    rows = query(
        "SELECT game_id, target_price FROM watchlist WHERE user_id = %s",
        (user_id,),
    )
    return dict(rows)


def expected_list():
    """{game_id: target_price} the recruiter should have after a reset."""
    expected = {}
    for game_id, title, steam_app_id, thumb_url, target_price in seed_recruiter.RECRUITER_GAMES:
        if target_price is None:
            expected[game_id] = None
        else:
            expected[game_id] = Decimal(str(target_price))
    return expected


def reset_fresh_recruiter():
    """Create the recruiter account and run the first reset, like the first cron run."""
    seed_recruiter.ensure_recruiter()
    seed_recruiter.reset_recruiter_watchlist()
    return recruiter_id()


# A game id that is not one of the 8 fixed ones
OTHER_GAME_ID = 1


# ---------------------------------------------------------------------------
# The fixed list itself
# ---------------------------------------------------------------------------


def test_fixed_list_has_8_games_and_hades_has_no_target():
    games = seed_recruiter.RECRUITER_GAMES
    assert len(games) == 8

    # No game twice
    assert len({game[0] for game in games}) == 8

    # Hades (196149) only follows the price, with no target
    targets = {game[0]: game[4] for game in games}
    assert targets[196149] is None


# ---------------------------------------------------------------------------
# 1, 6. New account: gets the 8 games, and the games are created if missing
# ---------------------------------------------------------------------------


def test_reset_gives_a_new_recruiter_the_8_games(clear_watchlist):
    # Empty database: no games, no list
    recruiter = reset_fresh_recruiter()

    # Exactly the 8 fixed games, with their fixed targets
    assert list_of(recruiter) == expected_list()


def test_reset_creates_missing_games_with_full_info(clear_watchlist):
    # The games table starts empty (the foreign key needs each game to exist)
    reset_fresh_recruiter()

    # All 8 are in the games table now, with title, Steam id and cover from the list
    saved = {
        row[0]: row[1:]
        for row in query("SELECT id, title, steam_app_id, thumb_url FROM games")
    }
    for game_id, title, steam_app_id, thumb_url, target_price in seed_recruiter.RECRUITER_GAMES:
        assert saved[game_id] == (title, steam_app_id, thumb_url)


# ---------------------------------------------------------------------------
# 2, 3, 4. Whatever a visitor changed goes back
# ---------------------------------------------------------------------------


def test_reset_brings_back_removed_games(clear_watchlist):
    # A visitor removed 3 of the 8 games
    recruiter = reset_fresh_recruiter()
    removed = [game[0] for game in seed_recruiter.RECRUITER_GAMES[:3]]
    for game_id in removed:
        run(
            "DELETE FROM watchlist WHERE user_id = %s AND game_id = %s",
            (recruiter, game_id),
        )

    seed_recruiter.reset_recruiter_watchlist()

    # All 8 are back
    assert list_of(recruiter) == expected_list()


def test_reset_takes_out_games_a_visitor_added(clear_watchlist):
    # A visitor added another game to the recruiter's list
    recruiter = reset_fresh_recruiter()
    add_game(OTHER_GAME_ID)
    run(
        "INSERT INTO watchlist (user_id, game_id) VALUES (%s, %s)",
        (recruiter, OTHER_GAME_ID),
    )

    seed_recruiter.reset_recruiter_watchlist()

    # Only the 8 fixed games are left
    assert list_of(recruiter) == expected_list()


def test_reset_puts_targets_back(clear_watchlist):
    # A visitor changed every target to 1.00 (Hades included)
    recruiter = reset_fresh_recruiter()
    run("UPDATE watchlist SET target_price = 1.00 WHERE user_id = %s", (recruiter,))

    seed_recruiter.reset_recruiter_watchlist()

    # Fixed targets again (and Hades back to no target)
    assert list_of(recruiter) == expected_list()


# ---------------------------------------------------------------------------
# 5. Other people's lists are never touched (proves the WHERE)
# ---------------------------------------------------------------------------


def test_reset_does_not_touch_other_lists(clear_watchlist):
    # test1 follows Hades (one of the recruiter's games) with target 3, and another game
    reset_fresh_recruiter()
    person = add_user("test1")
    add_game(OTHER_GAME_ID)
    run(
        "INSERT INTO watchlist (user_id, game_id, target_price) VALUES (%s, 196149, 3.00)",
        (person,),
    )
    run(
        "INSERT INTO watchlist (user_id, game_id) VALUES (%s, %s)",
        (person, OTHER_GAME_ID),
    )

    seed_recruiter.reset_recruiter_watchlist()

    # test1's list is exactly as it was
    assert list_of(person) == {196149: Decimal("3.00"), OTHER_GAME_ID: None}


# ---------------------------------------------------------------------------
# 7. Running twice is safe
# ---------------------------------------------------------------------------


def test_reset_twice_still_gives_8_games(clear_watchlist):
    # Two days of cron
    recruiter = reset_fresh_recruiter()
    seed_recruiter.reset_recruiter_watchlist()

    # Still the 8, no error, nothing doubled
    assert list_of(recruiter) == expected_list()
    assert query("SELECT COUNT(*) FROM games") == [(8,)]
