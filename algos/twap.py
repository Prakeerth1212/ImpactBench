from __future__ import annotations
from datetime import datetime, timedelta
from typing import List, Optional
from algos.base import Scheduler
from core.models import Order, ChildOrder
from data.volume_profile import IntradayVolumeProfile

class TWAPScheduler(Scheduler):
    def __init__(self, slice_interval_seconds: float = 60.0):
        if slice_interval_seconds <= 0:
            raise ValueError(f"slice_interval_seconds must be positive, got {slice_interval_seconds}")
        self.slice_interval_seconds = slice_interval_seconds

    def generate_schedule(
        self,
        order: Order,
        start_time: datetime,
        volume_profile: Optional[IntradayVolumeProfile] = None,) -> List[ChildOrder]:
        num_slices = self._num_slices(order.horizon_seconds)
        interval = timedelta(seconds=order.horizon_seconds / num_slices)
        base_qty = order.quantity / num_slices
        schedule: List[ChildOrder] = []
        allocated = 0.0
        for i in range(num_slices):
            if i == num_slices - 1:
                qty = order.quantity - allocated
            else:
                qty = base_qty
                allocated += qty
            schedule.append(
                ChildOrder(
                    parent_order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=qty,
                    scheduled_time=start_time + interval * i,
                )
            )

        self.validate_schedule(order, schedule)
        return schedule

    def _num_slices(self, horizon_seconds: float) -> int:
        return max(1, round(horizon_seconds / self.slice_interval_seconds))