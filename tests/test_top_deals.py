"""2c.1: top deals. top_deals.py saves today's biggest discounts; GET /top-deals shows them to anyone.

What these tests expect (Luiz writes the code):
- Table `top_deals`: position, game_id, title, thumb_url, store_id, sale_price,
  normal_price, savings, deal_id, recorded_on (no FK: the games are not in `games`).
- `top_deals.py`: imports `fetch_json` from app, has `main()`, makes ONE call
  `fetch_json("deals", params)` with steamRating 80, minimumReviewCount 10000,
  lowerPrice 1, pageSize 60, sortBy "Savings".
  Keeps only the FIRST deal of each game (the biggest discount), and at most 10 games.
  Success: replaces the whole table with the new deals (position = order CheapShark sent).
  CheapShark error or empty answer: sys.exit, the old list stays untouched.
- `GET /top-deals`: public, 200, list ordered by position, [] when the table is empty.
"""

import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest

import top_deals
from app import CheapSharkError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def query(sql, params=()):
    """Run one SELECT on the test database and return all rows."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(sql, params).fetchall()


def today_utc():
    """Today's date the way the collector computes it."""
    return datetime.now(timezone.utc).date()


def add_old_deal(position, title, recorded_on):
    """Put one deal straight in the table (an 'old' list from another day)."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            """
            INSERT INTO top_deals (position, game_id, title, thumb_url, store_id,
                                   sale_price, normal_price, savings, deal_id, recorded_on)
            VALUES (%s, %s, %s, 'https://example.com/old.jpg', 1, 5.00, 20.00, 75.00, %s, %s)
            """,
            (position, 9000 + position, title, f"old-{position}", recorded_on),
        )


def add_yesterdays_list():
    """Yesterday's top 3, so a test can check it was kept or replaced."""
    yesterday = today_utc() - timedelta(days=1)
    for position in (1, 2, 3):
        add_old_deal(position, f"Old game {position}", yesterday)


def saved_titles():
    return [row[0] for row in query("SELECT title FROM top_deals ORDER BY position")]


def fake_deal(number, store_id=1):
    """One deal shaped like CheapShark's `deals` answer (all values are strings)."""
    return {
        "gameID": str(100 + number),
        "title": f"Deal game {number}",
        "thumb": f"https://example.com/{number}.jpg",
        "storeID": str(store_id),
        "dealID": f"deal-{number}-store-{store_id}",
        "salePrice": "4.99",
        "normalPrice": "19.99",
        "savings": "75.037519",
        "steamRatingPercent": "92",
    }


@pytest.fixture
def clear_top_deals():
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("DELETE FROM top_deals")


@pytest.fixture
def fake_cheapshark(monkeypatch):
    """Replace the CheapShark call in top_deals.py with a fake one.

    Returns a list with the params of each call.
    Set `how_many` to choose how many deals come back (default 10, one per game),
    `answer` to send an exact list of deals instead,
    or `fail` to make the call raise a CheapSharkError.
    """

    class Calls(list):
        how_many = 10
        answer = None
        fail = False

    calls = Calls()

    def fake_fetch_json(endpoint, params):
        calls.append({"endpoint": endpoint, **params})
        if calls.fail:
            raise CheapSharkError("Too many requests", status_code=429)
        if calls.answer is not None:
            return calls.answer
        return [fake_deal(number) for number in range(1, calls.how_many + 1)]

    monkeypatch.setattr(top_deals, "fetch_json", fake_fetch_json)
    return calls


# ---------------------------------------------------------------------------
# Script: top_deals.py
# ---------------------------------------------------------------------------


def test_saves_ten_deals_dated_today(clear_top_deals, fake_cheapshark):
    top_deals.main()

    # 10 rows, positions 1 to 10 in the order CheapShark sent them, all dated today
    rows = query("SELECT position, title, recorded_on FROM top_deals ORDER BY position")
    assert rows == [(n, f"Deal game {n}", today_utc()) for n in range(1, 11)]


def test_saves_every_field(clear_top_deals, fake_cheapshark):
    top_deals.main()

    # Strings from CheapShark become numbers; savings keeps 2 decimals
    row = query(
        """
        SELECT game_id, title, thumb_url, store_id, sale_price, normal_price, savings, deal_id
        FROM top_deals
        WHERE position = 1
        """
    )
    assert row == [
        (
            101,
            "Deal game 1",
            "https://example.com/1.jpg",
            1,
            Decimal("4.99"),
            Decimal("19.99"),
            Decimal("75.04"),
            "deal-1-store-1",
        )
    ]


def test_asks_cheapshark_once_with_the_right_filters(clear_top_deals, fake_cheapshark):
    top_deals.main()

    # One call to "deals": well-rated (Steam >= 80), well-known (10000+ reviews),
    # not free (price > $1), 60 deals (room to drop repeated games), biggest discount first
    assert len(fake_cheapshark) == 1
    call = fake_cheapshark[0]
    assert call["endpoint"] == "deals"
    assert str(call["steamRating"]) == "80"
    assert str(call["minimumReviewCount"]) == "10000"
    assert str(call["lowerPrice"]) == "1"
    assert str(call["pageSize"]) == "60"
    assert call["sortBy"] == "Savings"


def test_same_game_in_two_stores_keeps_the_first_deal(clear_top_deals, fake_cheapshark):
    # Game 1 comes twice (store 1, then store 2), then game 2
    fake_cheapshark.answer = [fake_deal(1, store_id=1), fake_deal(1, store_id=2), fake_deal(2)]

    top_deals.main()

    # Game 1 once, with its first deal (the biggest discount); positions have no gap
    rows = query("SELECT position, title, store_id, deal_id FROM top_deals ORDER BY position")
    assert rows == [
        (1, "Deal game 1", 1, "deal-1-store-1"),
        (2, "Deal game 2", 1, "deal-2-store-1"),
    ]


def test_more_than_ten_games_keeps_the_first_ten(clear_top_deals, fake_cheapshark):
    # CheapShark sends 60 different games
    fake_cheapshark.how_many = 60

    top_deals.main()

    # Only the first 10 are saved
    assert saved_titles() == [f"Deal game {n}" for n in range(1, 11)]


def test_new_list_replaces_yesterdays(clear_top_deals, fake_cheapshark):
    # Yesterday's top 3 is in the table
    add_yesterdays_list()

    top_deals.main()

    # Only today's 10 are left, none of yesterday's
    assert saved_titles() == [f"Deal game {n}" for n in range(1, 11)]


def test_running_twice_on_the_same_day_keeps_ten(clear_top_deals, fake_cheapshark):
    top_deals.main()
    top_deals.main()

    # Replaced again, not added on top: still 10, not 20
    assert query("SELECT COUNT(*) FROM top_deals") == [(10,)]


def test_fewer_deals_saves_what_came(clear_top_deals, fake_cheapshark):
    # CheapShark only has 7 deals that match
    fake_cheapshark.how_many = 7

    top_deals.main()

    # The 7 are saved, no error
    assert saved_titles() == [f"Deal game {n}" for n in range(1, 8)]


def test_cheapshark_error_keeps_yesterdays_list(clear_top_deals, fake_cheapshark):
    add_yesterdays_list()
    fake_cheapshark.fail = True

    # Stops with an error message (sys.exit)
    with pytest.raises(SystemExit):
        top_deals.main()

    # Tried once, never again, and yesterday's list is untouched
    assert len(fake_cheapshark) == 1
    assert saved_titles() == ["Old game 1", "Old game 2", "Old game 3"]


def test_empty_answer_keeps_yesterdays_list(clear_top_deals, fake_cheapshark):
    add_yesterdays_list()
    fake_cheapshark.how_many = 0

    # An empty answer is treated like an error (decision 6a)
    with pytest.raises(SystemExit):
        top_deals.main()

    # Yesterday's list is untouched
    assert saved_titles() == ["Old game 1", "Old game 2", "Old game 3"]


# ---------------------------------------------------------------------------
# Endpoint: GET /top-deals
# ---------------------------------------------------------------------------


def test_top_deals_needs_no_login(clear_top_deals, client):
    add_old_deal(1, "Some game", today_utc())

    # No register, no login, no cookie
    response = client.get("/top-deals")

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_empty_table_returns_empty_list(clear_top_deals, client):
    response = client.get("/top-deals")

    # Nothing saved yet is not an error
    assert response.status_code == 200
    assert response.json() == []


def test_top_deals_in_position_order_with_every_field(clear_top_deals, client):
    # Saved out of order on purpose
    day = date(2026, 12, 3)
    add_old_deal(3, "Third", day)
    add_old_deal(1, "First", day)
    add_old_deal(2, "Second", day)

    response = client.get("/top-deals")

    assert response.status_code == 200
    items = response.json()
    assert [item["title"] for item in items] == ["First", "Second", "Third"]
    assert items[0] == {
        "position": 1,
        "game_id": 9001,
        "title": "First",
        "thumb_url": "https://example.com/old.jpg",
        "store_id": 1,
        "sale_price": 5.0,
        "normal_price": 20.0,
        "savings": 75.0,
        "deal_id": "old-1",
        "recorded_on": "2026-12-03",
    }
