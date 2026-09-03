"""
tests/test_day4_vwap.py

Sanity check for Day 4:
    1. Build a real intraday volume profile (reusing Day 2's synthetic-generation
       helper, but treating it AS IF it were real data for this test).
    2. Generate a VWAP schedule from it and confirm quantities sum exactly to
       the order size.
    3. Confirm slices are BIGGER near the open/close and SMALLER at midday --
       i.e. that volume weighting is actually doing something, not just
       reproducing TWAP by accident.
    4. Confirm VWAPScheduler refuses to run with volume_profile=None.
    5. Plot TWAP vs VWAP side by side so the shape difference is visible.

Run: python -m tests.test_day4_vwap
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from core.models import Order, Side, AlgoType
from data.volume_profile import build_real_profile
from algos.twap import TWAPScheduler
from algos.vwap import VWAPScheduler


def _make_fake_intraday_df(session_start: datetime, session_end: datetime) -> pd.DataFrame:
    """Same U-shaped generator as Day 2, standing in for real tick data."""
    minutes = int((session_end - session_start) / timedelta(minutes=1))
    timestamps = [session_start + timedelta(minutes=i) for i in range(minutes)]
    x = np.linspace(-1, 1, minutes)
    base_volume = 50_000 * (1.0 + 1.8 * x**2)
    noise = np.random.default_rng(7).normal(0, 3000, size=minutes)
    volume = np.clip(base_volume + noise, 1000, None)
    return pd.DataFrame({"timestamp": timestamps, "volume": volume})


def main():
    session_start = datetime(2026, 1, 5, 9, 30)
    session_end = datetime(2026, 1, 5, 16, 0)

    intraday_df = _make_fake_intraday_df(session_start, session_end)
    profile = build_real_profile(intraday_df, bucket_minutes=30)
    print(f"Built profile: {len(profile.bucket_starts)} buckets, is_synthetic={profile.is_synthetic}\n")

    # Order runs for the first 2 hours of the session (09:30 - 11:30),
    # deliberately NOT the full day, to exercise the re-normalization logic.
    order = Order(
        symbol="AAPL",
        side=Side.BUY,
        quantity=100_000,
        horizon_seconds=2 * 3600,
        algo=AlgoType.VWAP,
        created_at=session_start,
        arrival_price=190.00,
    )

    vwap_scheduler = VWAPScheduler()
    vwap_schedule = vwap_scheduler.generate_schedule(order, session_start, volume_profile=profile)

    print(f"VWAP schedule: {len(vwap_schedule)} slices")
    for c in vwap_schedule:
        print(f"  {c.scheduled_time.strftime('%H:%M')} | qty={c.quantity:,.0f}")

    total = sum(c.quantity for c in vwap_schedule)
    assert abs(total - order.quantity) < 1e-6, f"Expected {order.quantity}, got {total}"
    print(f"  Total = {total:,.0f} (matches order quantity exactly)\n")

    # First slice (09:30, near open) should be noticeably bigger than a slice
    # near 10:30-11:00 (midday-ish, lower volume) -- confirms weighting is real.
    first_qty = vwap_schedule[0].quantity
    middle_qty = vwap_schedule[len(vwap_schedule) // 2].quantity
    print(f"First slice (near open): {first_qty:,.0f} | Middle slice: {middle_qty:,.0f}")
    assert first_qty > middle_qty, "Expected the open slice to be larger than a midday slice"
    print("  Confirmed: open slice > midday slice (volume weighting is working)\n")

    # Guardrail: VWAP must refuse to run with no profile
    try:
        vwap_scheduler.generate_schedule(order, session_start, volume_profile=None)
        raise AssertionError("Expected ValueError when volume_profile is None")
    except ValueError as e:
        print(f"VWAPScheduler correctly refused with no profile: {e}\n")

    # Plot TWAP vs VWAP for the same order, side by side
    twap_scheduler = TWAPScheduler(slice_interval_seconds=1800)  # match VWAP's 30-min buckets
    twap_schedule = twap_scheduler.generate_schedule(order, session_start)
    _plot_comparison(twap_schedule, vwap_schedule, order)

    print("Day 4 sanity check passed.")


def _plot_comparison(twap_schedule, vwap_schedule, order) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)

    twap_times = [c.scheduled_time.strftime("%H:%M") for c in twap_schedule]
    twap_qty = [c.quantity for c in twap_schedule]
    axes[0].bar(twap_times, twap_qty, color="#55A868")
    axes[0].set_title("TWAP (equal slices)")
    axes[0].set_ylabel("Child order quantity")

    vwap_times = [c.scheduled_time.strftime("%H:%M") for c in vwap_schedule]
    vwap_qty = [c.quantity for c in vwap_schedule]
    axes[1].bar(vwap_times, vwap_qty, color="#C44E52")
    axes[1].set_title("VWAP (volume-weighted)")

    fig.suptitle(f"{order.side.value} {order.quantity:,.0f} {order.symbol} over {order.horizon_seconds/3600:.0f}h")
    fig.tight_layout()

    out_path = "outputs/day4_twap_vs_vwap.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved comparison plot to {out_path}")


if __name__ == "__main__":
    main()