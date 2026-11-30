import json
from datetime import datetime, timezone

from core.config import settings
from core.trading_calendar import as_moscow_date, trading_days_inclusive


def _path():
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return settings.DATA_DIR / "stop_cooldowns.json"


def _load() -> dict:
    path = _path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(data: dict) -> None:
    _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def record_stop(figi: str, ticker: str = "") -> None:
    if not figi:
        return
    data = _load()
    now = datetime.now(timezone.utc).isoformat()
    data[figi] = {"ticker": ticker, "stopped_at": now}
    stops = data.get("_stops", [])
    stops.append(now)
    data["_stops"] = stops[-50:]
    _save(data)


def buy_blocked(figi: str, today=None) -> bool:
    item = _load().get(figi)
    if not item:
        return False
    raw = item.get("stopped_at")
    if not raw:
        return False
    stopped = datetime.fromisoformat(raw)
    if stopped.tzinfo is None:
        stopped = stopped.replace(tzinfo=timezone.utc)
    day = today or as_moscow_date(datetime.now(timezone.utc))
    return trading_days_inclusive(as_moscow_date(stopped), day) <= 5


def stops_today(today=None) -> int:
    day = today or as_moscow_date(datetime.now(timezone.utc))
    count = 0
    for raw in _load().get("_stops", []):
        moment = datetime.fromisoformat(raw)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        if as_moscow_date(moment) == day:
            count += 1
    return count
