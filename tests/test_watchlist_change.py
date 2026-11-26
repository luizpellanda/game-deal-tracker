import os
from decimal import Decimal

import psycopg
import pytest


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


def run(sql, params=()):
    """Run one SQL command on the test database."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(sql, params)


def add_game(game_id):
    run("INSERT INTO games (id, title) VALUES (%s, %s)", (game_id, f"Game {game_id}"))


def follow(user_id, game_id, target_price=None):
    """Put a game straight in someone's watchlist."""
    run(
        "INSERT INTO watchlist (user_id, game_id, target_price) VALUES (%s, %s, %s)",
        (user_id, game_id, target_price),
    )


def target_in_db(user_id, game_id):
    """Read the saved target price of one item (Decimal or None)."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        row = conn.execute(
            "SELECT target_price FROM watchlist WHERE user_id = %s AND game_id = %s",
            (user_id, game_id),
        ).fetchone()
    return row[0]


# ---------------------------------------------------------------------------
# Who can change
# ---------------------------------------------------------------------------


def test_change_without_login_returns_401(clear_watchlist, client):
    # Nobody logged in
    response = client.patch("/watchlist/1", json={"target_price": 15})

    assert response.status_code == 401
    assert response.json()["detail"] == "Not logged in."


def test_change_game_not_in_list_returns_404(clear_watchlist, client):
    # Logged in, but game 1 was never added
    log_in(client, "test1")

    response = client.patch("/watchlist/1", json={"target_price": 15})

    assert response.status_code == 404
    assert response.json()["detail"] == "This game is not in your watchlist."


def test_change_game_only_in_someone_elses_list_returns_404(clear_watchlist, client):
    # A follows game 1 with target 20; B is logged in and does not follow it
    add_game(1)
    person_a = log_in(client, "test1")
    follow(person_a, 1, "20.00")
    log_in(client, "test2")

    # B tries to change it
    response = client.patch("/watchlist/1", json={"target_price": 5})

    # Same answer as a game nobody follows, and A's target is untouched
    assert response.status_code == 404
    assert response.json()["detail"] == "This game is not in your watchlist."
    assert target_in_db(person_a, 1) == Decimal("20.00")


# ---------------------------------------------------------------------------
# Changing the target
# ---------------------------------------------------------------------------


def test_change_target_returns_200_and_saves_it(clear_watchlist, client):
    # Game 1 in the list with target 20
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1, "20.00")

    # Change it to 15
    response = client.patch("/watchlist/1", json={"target_price": 15})

    # The answer shows the new value, and the database has it too
    assert response.status_code == 200
    assert response.json() == {"game_id": 1, "target_price": 15.0}
    assert target_in_db(user_id, 1) == Decimal("15.00")


def test_add_target_to_game_without_one(clear_watchlist, client):
    # Game 1 in the list with no target
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1, None)

    # Give it a target of 20
    response = client.patch("/watchlist/1", json={"target_price": 20})

    assert response.status_code == 200
    assert response.json()["target_price"] == 20.0
    assert target_in_db(user_id, 1) == Decimal("20.00")


def test_null_clears_the_target_and_keeps_the_game(clear_watchlist, client):
    # Game 1 in the list with target 20
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1, "20.00")

    # Clear the target
    response = client.patch("/watchlist/1", json={"target_price": None})

    # No target anymore, but the game is still in the list
    assert response.status_code == 200
    assert response.json() == {"game_id": 1, "target_price": None}
    assert target_in_db(user_id, 1) is None


def test_target_of_1000_is_accepted(clear_watchlist, client):
    # 1000 is the highest allowed value
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1, "20.00")

    response = client.patch("/watchlist/1", json={"target_price": 1000})

    assert response.status_code == 200
    assert target_in_db(user_id, 1) == Decimal("1000.00")


# ---------------------------------------------------------------------------
# Bad input
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target_price", [0, -5, 1000.01, 19.999])
def test_invalid_target_returns_422_and_keeps_old_value(
    clear_watchlist, client, target_price
):
    # Game 1 in the list with target 20
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1, "20.00")

    # Try a value outside the rules
    response = client.patch("/watchlist/1", json={"target_price": target_price})

    # Refused, and the old value stays
    assert response.status_code == 422
    assert target_in_db(user_id, 1) == Decimal("20.00")


def test_empty_body_returns_422_and_keeps_old_value(clear_watchlist, client):
    # Game 1 in the list with target 20
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1, "20.00")

    # Body without target_price: an error, NOT "clear the target"
    response = client.patch("/watchlist/1", json={})

    assert response.status_code == 422
    assert target_in_db(user_id, 1) == Decimal("20.00")


# ---------------------------------------------------------------------------
# Only the right row changes (proves the WHERE)
# ---------------------------------------------------------------------------


def test_only_the_chosen_game_changes(clear_watchlist, client):
    # The person follows games 1 and 2, both with target 20
    add_game(1)
    add_game(2)
    user_id = log_in(client, "test1")
    follow(user_id, 1, "20.00")
    follow(user_id, 2, "20.00")

    # Change only game 1
    response = client.patch("/watchlist/1", json={"target_price": 15})

    # Game 1 changed; game 2 did not (catches a WHERE without game_id)
    assert response.status_code == 200
    assert target_in_db(user_id, 1) == Decimal("15.00")
    assert target_in_db(user_id, 2) == Decimal("20.00")


def test_same_game_in_two_lists_changes_only_mine(clear_watchlist, client):
    # A and B both follow game 1 with target 20; B is the one logged in
    add_game(1)
    person_a = log_in(client, "test1")
    follow(person_a, 1, "20.00")
    person_b = log_in(client, "test2")
    follow(person_b, 1, "20.00")

    # B changes their target
    response = client.patch("/watchlist/1", json={"target_price": 15})

    # B's changed; A's did not (catches a WHERE without user_id)
    assert response.status_code == 200
    assert target_in_db(person_b, 1) == Decimal("15.00")
    assert target_in_db(person_a, 1) == Decimal("20.00")
