import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

import psycopg
from dotenv import load_dotenv

from app import CheapSharkError, fetch_json

CHEAPSHARK_MAX_IDS = 25  # CheapShark accepts up to 25 ids per call


def load_monitored_games(conn):
    """Return the games that are being monitored."""
    rows = conn.execute("SELECT DISTINCT game_id FROM watchlist").fetchall()

    game_ids = []
    for row in rows:
        game_ids.append(row[0])
    return game_ids


def save_price(conn, game_id, deal, today):
    return conn.execute(
        """
        INSERT INTO price_history (game_id, store_id, sale_price, normal_price, recorded_on)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (game_id, store_id, recorded_on) DO NOTHING
        """,
        (
            int(game_id),
            int(deal["storeID"]),
            Decimal(deal["price"]),
            Decimal(deal["retailPrice"]),
            today,
        ),
    ).rowcount


def main():
    load_dotenv()
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        sys.exit("DATABASE_URL is not set.")

    today = datetime.now(timezone.utc).date()

    with psycopg.connect(database_url) as conn:
        game_ids = load_monitored_games(conn)
    print(f"Games to collect: {len(game_ids)}.")

    if not game_ids:
        print("No games to collect.")
        return

    saved = 0
    skipped = 0
    batch_number = 0
    for start in range(0, len(game_ids), CHEAPSHARK_MAX_IDS):
        batch = game_ids[start : start + CHEAPSHARK_MAX_IDS]
        batch_number = batch_number + 1
        ids_text = ",".join(str(game_id) for game_id in batch)

        try:
            games = fetch_json("games", {"ids": ids_text})
        except CheapSharkError as e:
            sys.exit(
                f"Collector stopped at batch {batch_number}: {e}. "
                f"Saved before stopping: {saved}."
            )
        print(f"Batch {batch_number}: {len(games)} games received.")

        with psycopg.connect(database_url) as conn:
            for game_id, game in games.items():
                for deal in game["deals"]:
                    inserted = save_price(conn, game_id, deal, today)
                    if inserted == 1:
                        saved = saved + 1
                    else:
                        skipped = skipped + 1

    with psycopg.connect(database_url) as conn:
        row = conn.execute("SELECT COUNT(*) FROM price_history").fetchone()

    print(f"Saved: {saved}, skipped: {skipped}.")
    print(f"Rows in price_history: {row[0]}.")


if __name__ == "__main__":
    main()
