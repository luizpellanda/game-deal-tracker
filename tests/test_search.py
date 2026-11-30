"""2b leftover (0a): only logged-in people can use the CheapShark search."""

import pytest

import games


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def log_in(client, username):
    """Create an account and log in with it."""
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


@pytest.fixture
def fake_search(monkeypatch):
    """Replace the CheapShark call in games.py with a fake one.

    Returns the list of titles that were "asked" to CheapShark.
    Also empties the 10-minute search cache, so tests do not see each other's results.
    """
    games.GAME_SEARCH_CACHE.clear()
    calls = []

    def fake_fetch_json(endpoint, params):
        calls.append(params["title"])
        return [
            {
                "gameID": "612",
                "external": "Elden Ring",
                "cheapest": "39.99",
                "thumb": "https://example.com/612.jpg",
            }
        ]

    monkeypatch.setattr(games, "fetch_json", fake_fetch_json)
    return calls


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_search_without_login_returns_401_and_asks_nothing(
    clear_users, client, fake_search
):
    # Nobody logged in
    response = client.get("/games/search?title=elden")

    # Refused, and CheapShark was never asked
    assert response.status_code == 401
    assert response.json()["detail"] == "Not logged in."
    assert fake_search == []


def test_search_logged_in_works(clear_users, client, fake_search):
    log_in(client, "test1")

    response = client.get("/games/search?title=elden")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": 612,
            "title": "Elden Ring",
            "cheapest_price": 39.99,
            "thumb_url": "https://example.com/612.jpg",
        }
    ]
    assert fake_search == ["elden"]


def test_cached_result_is_not_given_to_someone_logged_out(
    clear_users, client, fake_search
):
    # A logged-in person searches: the result goes to the 10-minute cache
    log_in(client, "test1")
    client.get("/games/search?title=elden")

    # Log out and search the same title
    client.post("/auth/logout")
    response = client.get("/games/search?title=elden")

    # The login check comes BEFORE the cache: still 401
    assert response.status_code == 401
