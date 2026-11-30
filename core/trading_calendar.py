from datetime import date, datetime, timedelta, timezone

MSK = timezone(timedelta(hours=3))

HOLIDAYS = {
    (1, 1), (1, 2), (1, 3), (1, 4), (1, 7),
    (3, 8),
    (5, 9),
    (12, 31),
}


def is_trading_day(day: date) -> bool:
    if day.weekday() >= 5:
        return False
    return (day.month, day.day) not in HOLIDAYS


def as_moscow_date(moment: datetime) -> date:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(MSK).date()


def trading_days_inclusive(start: date, end: date) -> int:
    if end < start:
        return 0
    count = 0
    day = start
    while day <= end:
        if is_trading_day(day):
            count += 1
        day += timedelta(days=1)
    return count
