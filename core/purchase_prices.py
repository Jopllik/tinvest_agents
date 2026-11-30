import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from t_tech.invest import OperationState, OperationType

from core.client import invest_client
from core.config import settings


def _path() -> Path:
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return settings.DATA_DIR / "purchase_prices.json"


def _load() -> dict:
    path = _path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save(data: dict) -> None:
    _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def money_to_float(money) -> float:
    if money is None:
        return 0.0
    return float(money.units) + float(money.nano) / 1_000_000_000


def remember(figi: str, ticker: str, price: float, order_id: str = "", bought_at: datetime | None = None) -> None:
    if not figi or price <= 0:
        return
    moment = bought_at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    data = _load()
    data[figi] = {
        "ticker": ticker,
        "price": price,
        "order_id": order_id,
        "saved_at": moment.isoformat(),
    }
    _save(data)


def forget(figi: str) -> None:
    data = _load()
    if figi in data:
        del data[figi]
        _save(data)


def get_price(figi: str) -> float | None:
    purchase = get_purchase(figi)
    if not purchase:
        return None
    return purchase[0]


def get_purchase(figi: str) -> tuple[float, datetime] | None:
    item = _load().get(figi)
    if not item:
        return None
    price = float(item.get("price") or 0)
    if price <= 0:
        return None
    raw = item.get("saved_at")
    bought_at = datetime.now(timezone.utc)
    if raw:
        bought_at = datetime.fromisoformat(raw)
        if bought_at.tzinfo is None:
            bought_at = bought_at.replace(tzinfo=timezone.utc)
    return price, bought_at


def recover_from_operations(figi: str, ticker: str = "") -> float | None:
    now = datetime.now(timezone.utc)
    with invest_client.get_client() as client:
        ops = client.operations.get_operations(
            account_id=invest_client.get_account_id(),
            from_=now - timedelta(days=60),
            to=now,
            state=OperationState.OPERATION_STATE_EXECUTED,
            figi=figi,
        )
    buys = []
    for op in ops.operations:
        if op.operation_type != OperationType.OPERATION_TYPE_BUY:
            continue
        price = money_to_float(op.price)
        if price > 0:
            buys.append((op.date, price))
    if not buys:
        return None
    buys.sort(key=lambda item: item[0])
    bought_at, price = buys[-1]
    remember(figi, ticker, price, bought_at=bought_at)
    return price
