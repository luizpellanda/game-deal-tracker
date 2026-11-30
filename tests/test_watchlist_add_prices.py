"""4b: when POST /watchlist adds a game the system did not know, today's prices are saved right away."""

import os
from datetime import datetime, timezone
from decimal import Decimal

import psycopg

from conftest import NO_DEALS_GAME_ID


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def log_in(client, username):
    """Create an account and log in with it. Returns the user id."""
    register = client.post(
        "/auth/register",
        json={"username": username, "password": "pass12345"},
    )
    assert register.status_code == 201
    login = client.post(
        "/auth/login",
        json={"username": username, "password": "pass12345"},
    )
    assert login.status_code == 200
    return register.json()["id"]


def query(sql, params=()):
    """Run one SELECT on the test database and return all rows."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(sql, params).fetchall()


def today_utc():
    """Today's date the way the collector computes it."""
    return datetime.now(timezone.utc).date()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_new_game_saves_todays_prices(clear_watchlist, client, fake_cheapshark):
    # Game 10 is not in the games table yet
    log_in(client, "test1")

    response = client.post("/watchlist", json={"game_id": 10})

    # One row per store (the fake has 2), dated today in UTC
    assert response.status_code == 201
    rows = query(
        """
        SELECT store_id, sale_price, normal_price, recorded_on, deal_id
        FROM price_history
        WHERE game_id = 10
        ORDER BY store_id
        """
    )
    assert rows == [
        (1, Decimal("9.99"), Decimal("19.99"), today_utc(), "deal-1"),
        (2, Decimal("14.99"), Decimal("19.99"), today_utc(), "deal-2"),
    ]


def test_known_game_saves_no_new_prices(clear_watchlist, client, fake_cheapshark):
    # Game 10 is already in the games table, with no prices
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute("INSERT INTO games (id, title) VALUES (10, 'Known game')")
    log_in(client, "test1")

    response = client.post("/watchlist", json={"game_id": 10})

    # Added, but CheapShark was not asked, so no prices came with it
    assert response.status_code == 201
    assert fake_cheapshark == []
    assert query("SELECT COUNT(*) FROM price_history") == [(0,)]


def test_new_game_without_deals_is_added_with_no_prices(
    clear_watchlist, client, fake_cheapshark
):
    # CheapShark knows the game, but no store sells it right now
    log_in(client, "test1")

    response = client.post("/watchlist", json={"game_id": NO_DEALS_GAME_ID})

    # Added with no error, and nothing to save
    assert response.status_code == 201
    assert query("SELECT COUNT(*) FROM price_history") == [(0,)]


def test_new_game_shows_a_price_in_the_list_right_away(
    clear_watchlist, client, fake_cheapshark
):
    # Add a game the system did not know
    log_in(client, "test1")
    client.post("/watchlist", json={"game_id": 10, "target_price": 12})

    # The list already shows today's lowest price (store 1, $9.99), no need to wait for the collector
    items = client.get("/watchlist").json()
    assert len(items) == 1
    assert items[0]["lowest_price"] == 9.99
    assert items[0]["store_id"] == 1
    assert items[0]["deal_id"] == "deal-1"
    assert items[0]["recorded_on"] == today_utc().isoformat()
    assert items[0]["below_target"] is True
