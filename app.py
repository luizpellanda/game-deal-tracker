import requests

BASE_URL = "https://www.cheapshark.com/api/1.0/"
USER_AGENT = "dealwatch/1.0"
REQUEST_TIMEOUT = 30


class CheapSharkError(Exception):
    """CheapShark failed. status_code is its HTTP status (404, 429, ...) or None if it never answered."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def fetch_json(endpoint, params):
    try:
        response = requests.get(
            BASE_URL + endpoint,
            headers={"User-Agent": USER_AGENT},
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        if response.status_code == 429:
            wait_time = response.headers.get("Retry-After", "unknown")
            raise CheapSharkError(
                f"Rate limited on {endpoint} (429). Retry after {wait_time} seconds.",
                status_code=429,
            )
        response.raise_for_status()
    except requests.RequestException as e:
        # e.response exists when CheapShark answered with an error (like 404);
        # it is None when it never answered (timeout, no internet).
        status_code = e.response.status_code if e.response is not None else None
        raise CheapSharkError(
            f"Request to {endpoint} failed: {e}", status_code=status_code
        ) from e
    print(f"{endpoint} status: {response.status_code}")
    return response.json()
