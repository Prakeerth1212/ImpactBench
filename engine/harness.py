from __future__ import annotations
from datetime import datetime, timedelta
from typing import Optional
from algos.base import Scheduler, AdaptiveScheduler
from core.clock import SimulationClock
from core.models import ExecutionReport, Fill, Order
from data.volume_profile import IntradayVolumeProfile
from engine.adapter import MatchEngineAdapter
from engine.background_flow import BackgroundFlowGenerator

class SimulationHarness:
    def __init__(self,matchengine_repo_path: str,symbol: str,background_flow_seed: Optional[int] = None,background_flow_kwargs: Optional[dict] = None):
        self.matchengine_repo_path = matchengine_repo_path
        self.symbol = symbol
        self.background_flow_seed = background_flow_seed
        self.background_flow_kwargs = background_flow_kwargs or {}

        self.last_adapter: Optional[MatchEngineAdapter] = None

    def run(self,order: Order,scheduler,start_time: datetime,volume_profile: Optional[IntradayVolumeProfile] = None,order_type: str = "market",limit_price: Optional[float] = None,enable_background_flow: bool = True) -> ExecutionReport:
        adapter = MatchEngineAdapter(self.matchengine_repo_path)
        clock = SimulationClock(start_time=start_time)
        end_time = start_time + timedelta(seconds=order.horizon_seconds)

        if enable_background_flow:
            flow = BackgroundFlowGenerator(
                adapter,
                symbol=self.symbol,
                seed=self.background_flow_seed,
                **self.background_flow_kwargs,
            )
            flow.start(clock, end_time)

        all_fills: list[Fill] = []

        if isinstance(scheduler, AdaptiveScheduler):
            scheduler.attach(clock, adapter, order, end_time, order_type, limit_price, all_fills)
        else:
            # TWAP/VWAP-style: compute the whole plan upfront, then schedule
            # one submission event per child order.
            schedule = scheduler.generate_schedule(order, start_time, volume_profile=volume_profile)
            for child in schedule:
                def _submit(c=child):  # default-arg capture: avoids the classic late-binding closure bug
                    fills = adapter.submit_child_order(c, order_type=order_type, limit_price=limit_price)
                    all_fills.extend(fills)

                clock.schedule(child.scheduled_time, _submit, label=f"child_{child.child_order_id}")

        clock.run_until(end_time + timedelta(seconds=1))

        self.last_adapter = adapter
        return ExecutionReport(order=order, fills=all_fills)