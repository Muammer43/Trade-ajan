"""Order validation helpers."""
from __future__ import annotations

from app.core.exceptions import ValidationFailed

ORDER_TYPES = ("market", "limit", "stop")
SIDES = ("buy", "sell")


def validate_order(side: str, order_type: str, ref_price: float, stop_loss: float | None,
                   take_profit: float | None, limit_price: float | None, stop_price: float | None) -> None:
    if side not in SIDES:
        raise ValidationFailed("side must be buy or sell")
    if order_type not in ORDER_TYPES:
        raise ValidationFailed("order_type must be market, limit or stop")
    if stop_loss is None:
        raise ValidationFailed("a stop-loss is mandatory for every paper order (risk policy)")
    entry = {"market": ref_price, "limit": limit_price, "stop": stop_price}[order_type]
    if entry is None:
        raise ValidationFailed(f"{order_type} order requires a {'limit_price' if order_type == 'limit' else 'stop_price'}")
    d = 1 if side == "buy" else -1
    if (entry - stop_loss) * d <= 0:
        raise ValidationFailed("stop-loss must be below entry for buys and above entry for sells")
    if take_profit is not None and (take_profit - entry) * d <= 0:
        raise ValidationFailed("take-profit must be above entry for buys and below entry for sells")
    if order_type == "limit" and (limit_price - ref_price) * d > 0:
        raise ValidationFailed("a buy limit must be below the market (sell limit above); use a stop order instead")
    if order_type == "stop" and (stop_price - ref_price) * d < 0:
        raise ValidationFailed("a buy stop must be above the market (sell stop below); use a limit order instead")
