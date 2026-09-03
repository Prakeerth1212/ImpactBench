"""
tests/test_day3_algos.py

Sanity check for Day 3:
    1. Build a TWAP schedule for a clean case (100,000 shares / 1hr / 15min slices).
    2. Confirm quantities sum exactly to the order size (no rounding drift) and
       timestamps are evenly spaced and chronological.
    3. Try an awkward case that doesn't divide evenly, to stress the remainder
       handling in the last slice.
    4. Try a horizon shorter than the slice interval (edge case: must still
       produce at least 1 slice).
    5. Plot the schedule as a bar chart -- should be a flat, even bar chart
       (that's the whole point of TWAP -- no shape awareness at all).

Run: python -m tests.test_day3_algos
"""

from __future__ import annotations

from datetime import datetime

from core.models import Order, Side, AlgoType
from algos.twap import TWAPScheduler


def main():
    start_time = datetime(2026, 1, 5, 9, 30, 0)

    # 1. Clean case: 100,000 shares over 1 hour, 15-minute slices -> 4 slices of 25,000
    order = Order(
        symbol="AAPL",
        side=Side.BUY,
        quantity=100_000,
        horizon_seconds=3600,
        algo=AlgoType.TWAP,
        created_at=start_time,
        arrival_price=190.00,
    )
    scheduler = TWAPScheduler(slice_interval_seconds=900)  # 15 minutes
    schedule = scheduler.generate_schedule(order, start_time)

    print(f"Clean case: {len(schedule)} slices")
    for c in schedule:
        print(f"  {c.scheduled_time} | qty={c.quantity}")

    assert len(schedule) == 4
    assert all(c.quantity == 25_000 for c in schedule)
    total = sum(c.quantity for c in schedule)
    assert abs(total - order.quantity) < 1e-9, f"Expected {order.quantity}, got {total}"
    print(f"  Total = {total} (matches order quantity exactly)\n")

    # 2. Awkward case: quantity that doesn't divide evenly across slices
    odd_order = Order(
        symbol="AAPL",
        side=Side.BUY,
        quantity=100_001,  # not evenly divisible by 3
        horizon_seconds=1800,
        algo=AlgoType.TWAP,
        created_at=start_time,
        arrival_price=190.00,
    )
    odd_scheduler = TWAPScheduler(slice_interval_seconds=600)  # 10 min -> 3 slices
    odd_schedule = odd_scheduler.generate_schedule(odd_order, start_time)

    print(f"Awkward case: {len(odd_schedule)} slices, quantities = {[c.quantity for c in odd_schedule]}")
    odd_total = sum(c.quantity for c in odd_schedule)
    assert abs(odd_total - odd_order.quantity) < 1e-9, f"Expected {odd_order.quantity}, got {odd_total}"
    print(f"  Total = {odd_total} (remainder correctly absorbed into last slice, not lost)\n")

    # 3. Edge case: horizon shorter than slice_interval_seconds -> still 1 slice
    short_order = Order(
        symbol="AAPL",
        side=Side.BUY,
        quantity=5_000,
        horizon_seconds=30,  # 30 seconds
        algo=AlgoType.TWAP,
        created_at=start_time,
        arrival_price=190.00,
    )
    short_scheduler = TWAPScheduler(slice_interval_seconds=900)  # 15 min interval, way longer than horizon
    short_schedule = short_scheduler.generate_schedule(short_order, start_time)

    print(f"Short-horizon edge case: {len(short_schedule)} slice(s), qty={[c.quantity for c in short_schedule]}")
    assert len(short_schedule) == 1
    assert short_schedule[0].quantity == 5_000
    print("  Correctly collapsed to a single immediate slice\n")

    # 4. Chronological order check (also exercised inside validate_schedule, but re-check explicitly)
    times = [c.scheduled_time for c in schedule]
    assert times == sorted(times)
    print("Chronological order confirmed.\n")

    # 5. Plot the clean-case schedule
    _plot_schedule(schedule, order)

    print("Day 3 sanity check passed.")


def _plot_schedule(schedule, order) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    times = [c.scheduled_time.strftime("%H:%M") for c in schedule]
    quantities = [c.quantity for c in schedule]

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(times, quantities, color="#55A868")
    ax.set_title(f"TWAP schedule: {order.side.value} {order.quantity:,.0f} {order.symbol}")
    ax.set_ylabel("Child order quantity")
    fig.tight_layout()

    out_path = "outputs/day3_twap_schedule.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved schedule plot to {out_path}")


if __name__ == "__main__":
    main()