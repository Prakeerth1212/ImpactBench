from __future__ import annotations
from datetime import timedelta, datetime
from typing import List, Optional
from algos.base import Scheduler
from core.models import Order, ChildOrder
from data.volume_profile import IntradayVolumeProfile

class VWAPScheduler(Scheduler):
    def generate_schedule(
        self,
        order: Order,
        start_time: datetime,
        volume_profile: Optional[IntradayVolumeProfile] = None,
    ) -> List[ChildOrder]:
        if volume_profile is None:
            raise ValueError("VWAPScheduler requires a volume_profile -- build one first via ""data.volume_profile.get_volume_profile() (real data, or an ""explicit allow_synthetic=True opt-in). Refusing to silently ""fall back to time-equal slicing.")
        end_time = start_time + timedelta(seconds=order.horizon_seconds)
        relevant = [
            (bucket_start, weight)
            for bucket_start, weight in zip(volume_profile.bucket_starts, volume_profile.weights)
            if start_time <= bucket_start < end_time
        ]

        if not relevant:
            raise ValueError(
                f"No volume profile buckets fall within the order's window "
                f"[{start_time}, {end_time}). Check that the profile's session "
                f"covers this order's horizon."
            )

        total_weight = sum(w for _, w in relevant)
        schedule: List[ChildOrder] = []
        allocated = 0.0
        for i, (bucket_start, weight) in enumerate(relevant):
            if i == len(relevant) - 1:
                # last slice absorbs rounding remainder, same pattern as TWAP
                qty = order.quantity - allocated
            else:
                qty = order.quantity * (weight / total_weight)
                allocated += qty
            schedule.append(
                ChildOrder(
                    parent_order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    quantity=qty,
                    scheduled_time=bucket_start,
                )
            )
        self.validate_schedule(order, schedule)
        return schedule