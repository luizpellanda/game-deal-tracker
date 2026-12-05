import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

import psycopg
from dotenv import load_dotenv

from app import CheapSharkError, fetch_json

LOWER_PRICE = 1  # lowest price acceptable - to avoid garbage games
MIN_STEAM_RATING = 80
MIN_REVIEW_COUNT = 10000
DEALS_TO_ASK = 60  # extra room: the same game can come from several stores
TOP_DEALS_SIZE = 10


def main():
    load_dotenv()
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        sys.exit("DATABASE_URL is not set.")

    today = datetime.now(timezone.utc).date()

    try:
        deals = fetch_json(
            "deals",
            {
                "steamRating": MIN_STEAM_RATING,
                "minimumReviewCount": MIN_REVIEW_COUNT,
                "lowerPrice": LOWER_PRICE,
                "pageSize": DEALS_TO_ASK,
                "sortBy": "Savings",
            },
        )
    except CheapSharkError as e:
        sys.exit(f"CheapShark Error: {e}.")

    if not deals:
        sys.exit("CheapShark sent no deals. Kept the previous list.")

    # Keep the first deal of each game (the list comes sorted by discount, so it's the best one)
    seen_game_ids = []
    top_list = []
    for deal in deals:
        if deal["gameID"] not in seen_game_ids:
            seen_game_ids.append(deal["gameID"])
            top_list.append(deal)
            if len(top_list) == TOP_DEALS_SIZE:
                break

    with psycopg.connect(database_url) as conn:
        conn.execute(
            """
            DELETE FROM top_deals
            """
        )

        for position, deal in enumerate(top_list, start=1):
            conn.execute(
                """
                INSERT INTO top_deals (position, game_id, title, store_id, sale_price, normal_price, thumb_url, recorded_on, savings, deal_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    position,
                    int(deal["gameID"]),
                    deal["title"],
                    int(deal["storeID"]),
                    Decimal(deal["salePrice"]),
                    Decimal(deal["normalPrice"]),
                    deal["thumb"],
                    today,
                    Decimal(deal["savings"]),
                    deal["dealID"],
                ),
            )

    print(f"Saved {len(top_list)} top deals for {today}.")


if __name__ == "__main__":
    main()
