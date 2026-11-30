from datetime import date

from core.trading_calendar import is_trading_day, trading_days_inclusive


def test_purchase_day_counts_as_day_one():
    monday = date(2026, 11, 30)
    assert is_trading_day(monday)
    assert trading_days_inclusive(monday, monday) == 1


def test_seventh_trading_day_includes_purchase_day():
    start = date(2026, 11, 30)
    seventh = date(2026, 12, 8)
    assert trading_days_inclusive(start, seventh) == 7
    assert trading_days_inclusive(start, date(2026, 12, 7)) == 6


def test_weekend_and_holiday_do_not_count():
    assert not is_trading_day(date(2026, 12, 5))
    assert not is_trading_day(date(2026, 1, 7))
    assert is_trading_day(date(2026, 2, 23))
