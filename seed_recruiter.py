import os
import sys

import psycopg
from dotenv import load_dotenv

from auth import RECRUITER_USERNAME, password_hasher

load_dotenv()

RECRUITER_PASSWORD = os.getenv("RECRUITER_PASSWORD")
if not RECRUITER_PASSWORD:
    sys.exit("RECRUITER_PASSWORD is not set.")


DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    sys.exit("DATABASE_URL is not set.")


RECRUITER_GAMES = [
    # (CheapShark game id, title, Steam app id, cover URL, target price or None)
    (
        202278,
        "Baldur's Gate 3",
        "1086940",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1086940/3dd81008e9c385caf68152450c22353f6a8abec9/capsule_231x87.jpg?t=1777363040",
        "30.00",
    ),
    (
        298615,
        "Grand Theft Auto V Enhanced",
        "3240220",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/3240220/a318bd9affe8eee32984b18794b273c256e9b2d6/capsule_231x87.jpg?t=1781187782",
        "15.00",
    ),
    (
        236717,
        "ELDEN RING",
        "1245620",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1245620/capsule_231x87.jpg?t=1790290043",
        "40.00",
    ),
    (
        202350,
        "Cyberpunk 2077",
        "1091500",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1091500/e104809f1370b37190ab346ff28f2dbf5037fed6/capsule_231x87_alt_assets_9.jpg?t=1794474878",
        "20.00",
    ),
    (
        249998,
        "Hogwarts Legacy",
        "990080",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/990080/4617336bf98ab04289173328838f18303673457f/capsule_231x87.jpg?t=1790708992",
        "10.00",
    ),
    (
        287845,
        "Black Myth: Wukong",
        "2358720",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/2358720/b7f722ddd5e23503f598586aa3700dd4d827bb2d/capsule_231x87.jpg?t=1760601605",
        "45.00",
    ),
    (
        196149,
        "Hades",
        "1145360",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1145360/capsule_231x87.jpg?t=1758127023",
        None,
    ),  # only follows the price
    (
        268290,
        "HELLDIVERS 2",
        "553850",
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/553850/6de866c6fb786949a92a28d12f3e1c02d91bce60/capsule_231x87.jpg?t=1793395133",
        "25.00",
    ),
]


def ensure_recruiter():
    hashed = password_hasher.hash(RECRUITER_PASSWORD)

    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute(
            """
            INSERT INTO users (username, password_hash)
            VALUES (%s, %s)
            ON CONFLICT (username) DO NOTHING
            RETURNING id
            """,
            (RECRUITER_USERNAME, hashed),
        ).fetchone()

    if row is None:
        message = "Recruiter account already exists."
    else:
        message = f"Recruiter account created. Id: {row[0]}."

    print(message)


def reset_recruiter_watchlist():

    with psycopg.connect(DATABASE_URL) as conn:
        recruiter_id = conn.execute(
            """
            SELECT id FROM users
            WHERE username = %s
            """,
            (RECRUITER_USERNAME,),
        ).fetchone()[0]

        for game_id, title, steam_app_id, thumb_url, target_price in RECRUITER_GAMES:
            conn.execute(
                """
            INSERT INTO games (id, title, steam_app_id, thumb_url)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
                (game_id, title, steam_app_id, thumb_url),
            )

        conn.execute(
            """
            DELETE FROM watchlist WHERE user_id = %s
            """,
            (recruiter_id,),
        )

        for game_id, title, steam_app_id, thumb_url, target_price in RECRUITER_GAMES:
            conn.execute(
                """
                INSERT INTO watchlist (user_id, game_id, target_price)
                VALUES (%s, %s, %s)
                """,
                (recruiter_id, game_id, target_price),
            )

    print(f"Recruiter watchlist reset = {len(RECRUITER_GAMES)} games.")


def main():
    ensure_recruiter()
    reset_recruiter_watchlist()


if __name__ == "__main__":
    main()
