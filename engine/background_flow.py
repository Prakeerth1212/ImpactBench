from __future__ import annotations
from datetime import datetime, timedelta
from typing import Optional
from core.clock import SimulationClock
from engine.adapter import MatchEngineAdapter

class BackgroundFlowGenerator:

    def __init__(self,adapter: MatchEngineAdapter,symbol: str,arrival_rate: float = 50.0,seed: Optional[int] = None,**generator_kwargs):
        self.adapter = adapter
        self.symbol = symbol
        self.generator = adapter.OrderGenerator(
            symbol=symbol, arrival_rate=arrival_rate, seed=seed, **generator_kwargs
        )
        self.orders_submitted = 0
        self._end_time: Optional[datetime] = None

    def start(self, clock: SimulationClock, end_time: datetime) -> None:
        self._end_time = end_time
        self._schedule_next(clock)

    def _schedule_next(self, clock: SimulationClock) -> None:
        dt, order = self.generator.next_order()
        when = clock.now + timedelta(seconds=dt)

        if when >= self._end_time:
            return

        def _fire():
            self.adapter.submit_raw_order(order, timestamp=clock.now)
            self.orders_submitted += 1
            self._schedule_next(clock)

        clock.schedule(when, _fire, label=f"noise_order_{order.order_id}")