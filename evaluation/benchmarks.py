from __future__ import annotations
from datetime import datetime
from typing import Optional
from core.models import ExecutionReport, Side
from engine.adapter import MatchEngineAdapter
from impact.almgren_chriss import AlmgrenChrissTrajectory

def _side_sign(side: Side) -> int:
    # BUY: paying more than benchmark = positive (cost). SELL: flip it.
    return 1 if side == Side.BUY else -1

def implementation_shortfall_bps(report: ExecutionReport) -> Optional[float]:
    if not report.fills:
        return None

    order = report.order
    if order.arrival_price is None:
        raise ValueError(f"Order {order.order_id} has no arrival_price set -- cannot compute shortfall")

    avg_price = report.avg_fill_price
    sign = _side_sign(order.side)
    return sign * (avg_price - order.arrival_price) / order.arrival_price * 10_000

def interval_vwap_bps(report: ExecutionReport,adapter: MatchEngineAdapter,start_time: datetime,end_time: datetime,) -> Optional[float]:

    if not report.fills:
        return None

    trades = adapter.get_trade_log(symbol=report.order.symbol, start_time=start_time, end_time=end_time)
    if not trades:
        return None

    total_notional = sum(trade.price * trade.quantity for _, trade in trades)
    total_quantity = sum(trade.quantity for _, trade in trades)
    if total_quantity == 0:
        return None

    market_vwap = total_notional / total_quantity
    avg_price = report.avg_fill_price
    sign = _side_sign(report.order.side)
    return sign * (avg_price - market_vwap) / market_vwap * 10_000

def almgren_chriss_cost_bps(trajectory: AlmgrenChrissTrajectory, order_quantity: float, arrival_price: float) -> float:

    notional = order_quantity * arrival_price
    if notional == 0:
        raise ValueError("Cannot compute bps against zero notional")
    return trajectory.expected_cost / notional * 10_000

def populate_report(
    report: ExecutionReport,
    adapter: Optional[MatchEngineAdapter] = None,
    window_start: Optional[datetime] = None,
    window_end: Optional[datetime] = None,
    ac_trajectory: Optional[AlmgrenChrissTrajectory] = None,
) -> ExecutionReport:
    report.implementation_shortfall_bps = implementation_shortfall_bps(report)

    if adapter is not None and window_start is not None and window_end is not None:
        report.interval_vwap_bps = interval_vwap_bps(report, adapter, window_start, window_end)

    if ac_trajectory is not None:
        report.almgren_chriss_cost_bps = almgren_chriss_cost_bps(
            ac_trajectory, report.order.quantity, report.order.arrival_price
        )

    return report