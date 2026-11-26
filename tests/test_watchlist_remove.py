import os

import psycopg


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


def query(sql, params=()):
    """Run one SELECT on the test database and return all rows."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        return conn.execute(sql, params).fetchall()


def add_game(game_id):
    run("INSERT INTO games (id, title) VALUES (%s, %s)", (game_id, f"Game {game_id}"))


def follow(user_id, game_id, target_price=None):
    """Put a game straight in someone's watchlist."""
    run(
        "INSERT INTO watchlist (user_id, game_id, target_price) VALUES (%s, %s, %s)",
        (user_id, game_id, target_price),
    )


def games_of(user_id):
    """The game ids in one person's watchlist, in order."""
    rows = query(
        "SELECT game_id FROM watchlist WHERE user_id = %s ORDER BY game_id",
        (user_id,),
    )
    return [row[0] for row in rows]


# ---------------------------------------------------------------------------
# Who can remove
# ---------------------------------------------------------------------------


def test_remove_without_login_returns_401(clear_watchlist, client):
    # Nobody logged in
    response = client.delete("/watchlist/1")

    assert response.status_code == 401
    assert response.json()["detail"] == "Not logged in."


def test_remove_game_not_in_list_returns_404(clear_watchlist, client):
    # Logged in, but game 1 was never added
    log_in(client, "test1")

    response = client.delete("/watchlist/1")

    assert response.status_code == 404
    assert response.json()["detail"] == "This game is not in your watchlist."


def test_remove_game_only_in_someone_elses_list_returns_404(clear_watchlist, client):
    # A follows game 1; B is logged in and does not follow it
    add_game(1)
    person_a = log_in(client, "test1")
    follow(person_a, 1)
    log_in(client, "test2")

    # B tries to remove it
    response = client.delete("/watchlist/1")

    # Same answer as a game nobody follows, and A still has it
    assert response.status_code == 404
    assert response.json()["detail"] == "This game is not in your watchlist."
    assert games_of(person_a) == [1]


# ---------------------------------------------------------------------------
# Removing
# ---------------------------------------------------------------------------


def test_remove_game_returns_200_and_takes_it_out(clear_watchlist, client):
    # Game 1 in the list
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1)

    response = client.delete("/watchlist/1")

    # Gone from the list
    assert response.status_code == 200
    assert response.json()["detail"] == "Game removed from your watchlist."
    assert games_of(user_id) == []


def test_remove_twice_returns_404_the_second_time(clear_watchlist, client):
    # Game 1 in the list
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1)

    # First time removes it; second time there is nothing to remove
    first = client.delete("/watchlist/1")
    second = client.delete("/watchlist/1")

    assert first.status_code == 200
    assert second.status_code == 404


def test_game_and_its_prices_stay_after_removing(clear_watchlist, client):
    # Game 1 with one price, in the list
    add_game(1)
    run(
        """
        INSERT INTO price_history (game_id, store_id, sale_price, normal_price, recorded_on)
        VALUES (1, 1, 9.99, 19.99, '2026-11-26')
        """
    )
    user_id = log_in(client, "test1")
    follow(user_id, 1)

    client.delete("/watchlist/1")

    # Only the watchlist row is gone: the game and its history stay
    assert query("SELECT id FROM games") == [(1,)]
    assert query("SELECT COUNT(*) FROM price_history WHERE game_id = 1") == [(1,)]


def test_add_again_after_removing(clear_watchlist, client, fake_cheapshark):
    # Game 1 in the list
    add_game(1)
    user_id = log_in(client, "test1")
    follow(user_id, 1)

    # Remove it, then add it back
    client.delete("/watchlist/1")
    response = client.post("/watchlist", json={"game_id": 1})

    # Added again (no "already in your watchlist"), and no CheapShark call:
    # the game was still in the games table
    assert response.status_code == 201
    assert games_of(user_id) == [1]
    assert fake_cheapshark == []


# ---------------------------------------------------------------------------
# Only the right row goes (proves the WHERE)
# ---------------------------------------------------------------------------


def test_only_the_chosen_game_is_removed(clear_watchlist, client):
    # The person follows games 1 and 2
    add_game(1)
    add_game(2)
    user_id = log_in(client, "test1")
    follow(user_id, 1)
    follow(user_id, 2)

    # Remove only game 1
    response = client.delete("/watchlist/1")

    # Game 2 is still there (catches a WHERE without game_id)
    assert response.status_code == 200
    assert games_of(user_id) == [2]


def test_same_game_in_two_lists_removes_only_mine(clear_watchlist, client):
    # A and B both follow game 1; B is the one logged in
    add_game(1)
    person_a = log_in(client, "test1")
    follow(person_a, 1)
    person_b = log_in(client, "test2")
    follow(person_b, 1)

    # B removes it
    response = client.delete("/watchlist/1")

    # Gone from B's list, still in A's (catches a WHERE without user_id)
    assert response.status_code == 200
    assert games_of(person_b) == []
    assert games_of(person_a) == [1]
