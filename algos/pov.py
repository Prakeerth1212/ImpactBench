from __future__ import annotations
from datetime import datetime, timedelta
from typing import Callable, List, Optional
from algos.base import AdaptiveScheduler
from core.models import ChildOrder, Fill, Order

class POVScheduler(AdaptiveScheduler):
    def __init__(self,decision_interval_seconds: float = 30.0,min_clip_shares: float = 1.0,on_decision: Optional[Callable[[datetime, datetime, float, float, float], None]] = None,):
        self.decision_interval_seconds = decision_interval_seconds
        self.min_clip_shares = min_clip_shares
        self.on_decision = on_decision

    def attach(self,clock,adapter,order: Order,end_time: datetime,order_type: str,limit_price: Optional[float],all_fills: List[Fill],) -> None:
        if order.participation_rate is None:
            raise ValueError("POVScheduler requires order.participation_rate to be set")

        state = {"remaining": order.quantity, "last_decision_time": clock.now}

        def _decide():
            if state["remaining"] <= 0:
                return  

            window_start = state["last_decision_time"]
            window_end = clock.now
            market_volume = adapter.get_market_trade_volume(
                order.symbol, window_start, window_end, exclude_own=True
            )
            state["last_decision_time"] = window_end

            target_qty = min(order.participation_rate * market_volume, state["remaining"])

            filled_now = 0.0
            if target_qty >= self.min_clip_shares:
                child = ChildOrder(
                    parent_order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=target_qty,
                    scheduled_time=clock.now,
                )
                fills = adapter.submit_child_order(child, order_type=order_type, limit_price=limit_price)
                all_fills.extend(fills)
                filled_now = sum(f.quantity for f in fills)
                state["remaining"] -= filled_now

            if self.on_decision is not None:
                self.on_decision(window_start, window_end, market_volume, target_qty, filled_now)

            next_time = clock.now + timedelta(seconds=self.decision_interval_seconds)
            if next_time < end_time and state["remaining"] > 0:
                clock.schedule(next_time, _decide, label="pov_decision")

        first_decision_time = clock.now + timedelta(seconds=self.decision_interval_seconds)
        if first_decision_time < end_time:
            clock.schedule(first_decision_time, _decide, label="pov_decision")