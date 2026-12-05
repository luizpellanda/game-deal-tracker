import config


def test_tests_use_the_test_database():
    assert config.DATABASE_URL.endswith("/game_deals_test")
