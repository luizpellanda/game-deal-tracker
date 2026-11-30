from decimal import Decimal


def save_price(conn, game_id, deal, today):
    return conn.execute(
        """
        INSERT INTO price_history (game_id, store_id, sale_price, normal_price, recorded_on, deal_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (game_id, store_id, recorded_on) DO NOTHING
        """,
        (
            int(game_id),
            int(deal["storeID"]),
            Decimal(deal["price"]),
            Decimal(deal["retailPrice"]),
            today,
            deal["dealID"],
        ),
    ).rowcount
