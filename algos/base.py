from __future__ import annotations
from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional
from core.models import Order, ChildOrder, Fill
from data.volume_profile import IntradayVolumeProfile

class Scheduler(ABC):
    @abstractmethod
    def generate_schedule(self,order: Order,start_time: datetime,volume_profile: Optional[IntradayVolumeProfile] = None) -> List[ChildOrder]:
        raise NotImplementedError

    def validate_schedule(self, order: Order, schedule: List[ChildOrder]) -> None:
        if not schedule:
            raise ValueError(f"Scheduler produced an empty schedule for order {order.order_id}")

        total_qty = sum(c.quantity for c in schedule)
        if abs(total_qty - order.quantity) > 1e-6:
            raise ValueError(
                f"Schedule quantity mismatch for order {order.order_id}: "
                f"schedule totals {total_qty}, order requires {order.quantity}"
            )

        times = [c.scheduled_time for c in schedule]
        if times != sorted(times):
            raise ValueError(f"Schedule for order {order.order_id} is not in chronological order")

class AdaptiveScheduler(ABC):
    @abstractmethod
    def attach(self,clock, adapter,order: Order,end_time: datetime,order_type: str,limit_price: Optional[float],all_fills: List[Fill],) -> None:
        raise NotImplementedError