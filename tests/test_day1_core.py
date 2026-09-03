"""
test_day1.py

Quick sanity check for Day 1: instantiate a dummy parent order from a config,
step a simulation clock through a few dummy "child order release" events, and
confirm everything holds together before algos/ and engine/ exist.

Run: python test_day1.py
"""

from datetime import datetime, timedelta

from core.config import SimulationConfig
from core.models import Order, ChildOrder, Fill, ExecutionReport, Side, AlgoType
from core.clock import SimulationClock


def main():
    # 1. Build a config, as if it came from a YAML file or an API request later
    config = SimulationConfig.from_dict(
        {
            "symbol": "AAPL",
            "side": "buy",
            "quantity": 100_000,
            "horizon_seconds": 3600,
            "algo": "twap",
            "risk_aversion": 1e-6,
        }
    )
    print("Config loaded:", config.to_dict())

    # 2. Build the parent Order from the config
    start_time = datetime(2026, 1, 1, 9, 30, 0)
    order = Order(
        symbol=config.symbol,
        side=config.side,
        quantity=config.quantity,
        horizon_seconds=config.horizon_seconds,
        algo=config.algo,
        created_at=start_time,
        arrival_price=190.00,  # dummy arrival price, real loader comes in Day 2
        risk_aversion=config.risk_aversion,
    )
    print(f"\nParent order created: {order.order_id} | {order.side.value} {order.quantity} {order.symbol}")

    # 3. Fake a naive equal-slice schedule (4 slices) just to prove the clock works --
    #    this is NOT the real TWAP implementation, that's Day 3.
    num_slices = 4
    slice_qty = order.quantity / num_slices
    interval = timedelta(seconds=order.horizon_seconds / num_slices)

    clock = SimulationClock(start_time=start_time)
    fills = []

    def make_child_and_fill(scheduled_time):
        child = ChildOrder(
            parent_order_id=order.order_id,
            symbol=order.symbol,
            side=order.side,
            quantity=slice_qty,
            scheduled_time=scheduled_time,
        )
        # Dummy fill at a fixed price -- MatchEngine adapter (Day 6) replaces this
        fill = Fill(
            parent_order_id=order.order_id,
            child_order_id=child.child_order_id,
            price=190.00,
            quantity=child.quantity,
            timestamp=clock.now,
        )
        fills.append(fill)
        print(f"  [{clock.now}] filled child {child.child_order_id[:8]} qty={fill.quantity:.0f} @ {fill.price}")

    print("\nScheduling dummy child order releases...")
    for i in range(num_slices):
        when = start_time + interval * (i + 1)
        clock.schedule(when, lambda t=when: make_child_and_fill(t), label=f"slice_{i}")

    print("Running clock...")
    clock.run_until(start_time + timedelta(seconds=order.horizon_seconds) + timedelta(seconds=1))

    # 4. Aggregate into an ExecutionReport
    report = ExecutionReport(order=order, fills=fills)
    print(f"\nExecutionReport for {order.order_id}:")
    print(f"  filled_quantity = {report.filled_quantity}")
    print(f"  avg_fill_price  = {report.avg_fill_price}")
    print(f"  is_fully_filled = {report.is_fully_filled}")

    assert report.is_fully_filled, "Sanity check failed: order should be fully filled"
    print("\nDay 1 sanity check passed.")


if __name__ == "__main__":
    main()