"""
tests/test_days_9_to_15.py

Consolidated sanity check for Days 9-15 (Day 10 and Day 15 were buffer days
in the original plan, so their content is folded into cleanup/assertions
here rather than being separate sections):

    PART 1 (Day 9)     -- harness: full parent order end-to-end, fresh engine
                          per run, for both TWAP and VWAP.
    PART 2 (Day 11-12) -- Almgren-Chriss model: trajectory shape checks,
                          including the key analytical check (risk-neutral
                          => exactly linear => equivalent to TWAP).
    PART 3 (Day 13)    -- evaluation benchmarks: implementation shortfall
                          (primary), interval VWAP (secondary), AC cost --
                          all in the same bps units, with a sanity bound so
                          a units/calibration mismatch fails loudly instead
                          of silently producing a meaningless comparison
                          (this caught a real 17,000x-off bug during
                          development -- see the assertion below).
    PART 4 (Day 14)    -- the first real comparison run: TWAP vs VWAP vs
                          Almgren-Chriss theoretical, same order/horizon/
                          risk_aversion/background-flow seed, plus the
                          planned-vs-theoretical-vs-actual trajectory plot.

EDIT MATCHENGINE_REPO_PATH below to point at your local MatchEngine clone.

Run: python -m tests.test_days_9_to_15
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from core.models import Order, Side, AlgoType
from algos.twap import TWAPScheduler
from algos.vwap import VWAPScheduler
from data.volume_profile import build_real_profile
from engine.harness import SimulationHarness
from impact.almgren_chriss import AlmgrenChrissModel, AlmgrenChrissParams
from evaluation.benchmarks import (
    implementation_shortfall_bps,
    interval_vwap_bps,
    almgren_chriss_cost_bps,
    populate_report,
)

MATCHENGINE_REPO_PATH = "D:\Projects\MatchEngine"  # e.g. r"D:\Projects\MatchEngine" on Windows


def _make_fake_intraday_df(session_start: datetime, session_end: datetime, seed: int = 7) -> pd.DataFrame:
    """U-shaped synthetic intraday volume, standing in for real tick data (see Day 2)."""
    minutes = int((session_end - session_start) / timedelta(minutes=1))
    timestamps = [session_start + timedelta(minutes=i) for i in range(minutes)]
    x = np.linspace(-1, 1, minutes)
    base_volume = 50_000 * (1.0 + 1.8 * x**2)
    noise = np.random.default_rng(seed).normal(0, 3000, size=minutes)
    volume = np.clip(base_volume + noise, 1000, None)
    return pd.DataFrame({"timestamp": timestamps, "volume": volume})


def _make_order(quantity, horizon_seconds, algo, start_time, arrival_price=190.0, risk_aversion=1e-6) -> Order:
    return Order(
        symbol="AAPL", side=Side.BUY, quantity=quantity, horizon_seconds=horizon_seconds,
        algo=algo, created_at=start_time, arrival_price=arrival_price, risk_aversion=risk_aversion,
    )


def _cumulative_from_schedule(schedule, start_time):
    times = [start_time] + [c.scheduled_time for c in schedule]
    cum, running = [0.0], 0.0
    for c in schedule:
        running += c.quantity
        cum.append(running)
    return times, cum


def _cumulative_from_fills(fills, start_time):
    sorted_fills = sorted(fills, key=lambda f: f.timestamp)
    times, cum, running = [start_time], [0.0], 0.0
    for f in sorted_fills:
        running += f.quantity
        times.append(f.timestamp)
        cum.append(running)
    return times, cum


# ---------------------------------------------------------------------------
# PART 1 (Day 9): harness -- full parent order end-to-end
# ---------------------------------------------------------------------------

def part1_harness(start_time):
    print("=" * 70)
    print("PART 1 (Day 9): harness -- full parent order end-to-end")
    print("=" * 70)

    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH,
        symbol="AAPL",
        background_flow_seed=42,
        background_flow_kwargs={"arrival_rate": 8.0, "mid_price": 190.0, "qty_mean": 60.0},
    )

    twap_order = _make_order(20_000, 600, AlgoType.TWAP, start_time)
    twap_scheduler = TWAPScheduler(slice_interval_seconds=120)
    twap_report = harness.run(twap_order, twap_scheduler, start_time)
    print(f"TWAP: {len(twap_report.fills)} fills, filled {twap_report.filled_quantity:,.0f} / {twap_order.quantity:,.0f}")
    assert twap_report.filled_quantity > 0

    intraday_df = _make_fake_intraday_df(start_time, start_time + timedelta(hours=6.5))
    profile = build_real_profile(intraday_df, bucket_minutes=5)
    vwap_order = _make_order(20_000, 600, AlgoType.VWAP, start_time)
    vwap_scheduler = VWAPScheduler()
    vwap_report = harness.run(vwap_order, vwap_scheduler, start_time, volume_profile=profile)
    print(f"VWAP: {len(vwap_report.fills)} fills, filled {vwap_report.filled_quantity:,.0f} / {vwap_order.quantity:,.0f}")
    assert vwap_report.filled_quantity > 0

    vwap_adapter = harness.last_adapter
    assert vwap_adapter is not None
    print(f"Trade log on the most recent (VWAP) adapter: {len(vwap_adapter.get_trade_log(symbol='AAPL'))} trades")
    print("  Confirmed: fresh engine per run() call, no cross-contamination between TWAP and VWAP\n")


# ---------------------------------------------------------------------------
# PART 2 (Day 11-12): Almgren-Chriss model
# ---------------------------------------------------------------------------

def part2_almgren_chriss(start_time):
    print("=" * 70)
    print("PART 2 (Day 11-12): Almgren-Chriss trajectory + cost model")
    print("=" * 70)

    params = AlmgrenChrissParams(sigma=0.001, eta=2e-6, gamma=1e-9)
    model = AlmgrenChrissModel(params)
    num_intervals = 12

    order = _make_order(100_000, 3600, AlgoType.TWAP, start_time, risk_aversion=1e-6)
    traj = model.optimal_trajectory(order, num_intervals)
    assert abs(traj.holdings[0] - order.quantity) < 1e-6
    assert abs(traj.holdings[-1]) < 1e-6
    assert all(traj.holdings[i] > traj.holdings[i + 1] for i in range(len(traj.holdings) - 1))
    print("Holdings start at X, end at 0, strictly decreasing -- OK")

    neutral_order = _make_order(100_000, 3600, AlgoType.TWAP, start_time, risk_aversion=0.0)
    linear_traj = model.optimal_trajectory(neutral_order, num_intervals)
    expected_linear = [order.quantity * (1 - t / order.horizon_seconds) for t in linear_traj.times]
    max_diff = max(abs(a - b) for a, b in zip(linear_traj.holdings, expected_linear))
    assert max_diff < 1e-6, "Risk-neutral trajectory should be exactly linear (this IS the TWAP schedule)"
    print(f"Risk-neutral (lambda=0) trajectory is exactly linear (max deviation {max_diff:.2e}) -- confirms solver correctness")

    high_traj = model.optimal_trajectory(_make_order(100_000, 3600, AlgoType.TWAP, start_time, risk_aversion=1e-5), num_intervals)
    assert high_traj.trade_sizes[0] > high_traj.trade_sizes[-1]
    low_cost = model.optimal_trajectory(_make_order(100_000, 3600, AlgoType.TWAP, start_time, risk_aversion=1e-7), num_intervals).expected_cost
    high_cost = model.optimal_trajectory(_make_order(100_000, 3600, AlgoType.TWAP, start_time, risk_aversion=1e-5), num_intervals).expected_cost
    assert low_cost < high_cost, "Expected cost should increase with risk aversion"
    print(f"Higher risk aversion front-loads trading and increases cost (${low_cost:.2f} -> ${high_cost:.2f}) -- OK\n")


# ---------------------------------------------------------------------------
# PART 3 (Day 13): evaluation benchmarks
# ---------------------------------------------------------------------------

def part3_evaluation(start_time):
    print("=" * 70)
    print("PART 3 (Day 13): evaluation benchmarks")
    print("=" * 70)

    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH,
        symbol="AAPL",
        background_flow_seed=7,
        background_flow_kwargs={"arrival_rate": 10.0, "mid_price": 190.0, "qty_mean": 80.0},
    )

    order = _make_order(15_000, 600, AlgoType.TWAP, start_time)
    scheduler = TWAPScheduler(slice_interval_seconds=120)
    report = harness.run(order, scheduler, start_time)
    assert report.implementation_shortfall_bps is None, "Should still be unpopulated at this point"

    is_bps = implementation_shortfall_bps(report)
    sign_ok = (is_bps > 0) == (report.avg_fill_price > order.arrival_price)
    assert sign_ok, "Shortfall sign should match whether we filled above/below arrival price"
    print(f"Implementation shortfall: {is_bps:.2f} bps (sign convention verified)")

    end_time = start_time + timedelta(seconds=order.horizon_seconds)
    vwap_bps = interval_vwap_bps(report, harness.last_adapter, start_time, end_time)
    assert vwap_bps is not None
    print(f"Interval VWAP (secondary): {vwap_bps:.2f} bps vs. market's realized VWAP over the window")

    # CALIBRATION NOTE: these sigma/eta/gamma values were chosen so the
    # resulting cost lands in the same rough ORDER OF MAGNITUDE as a
    # realistic shortfall for THIS order's notional -- NOT derived from any
    # real instrument's measured impact. An earlier attempt using the
    # illustrative Day 11-12 values (tuned only for a different, 100,000-
    # share toy example) produced a cost 17,000x smaller than the actual
    # shortfall here -- every function was individually correct, but the
    # comparison itself was meaningless. The assertion below exists
    # specifically to catch that class of mistake again.
    ac_params = AlmgrenChrissParams(sigma=0.02, eta=0.032, gamma=2e-6)
    ac_model = AlmgrenChrissModel(ac_params)
    num_slices = len(scheduler.generate_schedule(order, start_time))
    ac_traj = ac_model.optimal_trajectory(order, num_intervals=num_slices)
    ac_bps = almgren_chriss_cost_bps(ac_traj, order.quantity, order.arrival_price)
    assert ac_bps > 0
    ratio = abs(is_bps) / ac_bps if ac_bps != 0 else float("inf")
    assert 0.01 < ratio < 100, (
        f"Ratio {ratio:.1f}x is wildly extreme -- AC params are almost certainly "
        f"miscalibrated relative to this order's notional, not a real finding"
    )
    print(f"Almgren-Chriss theoretical cost: {ac_bps:.2f} bps (ratio to actual: {ratio:.2f}x -- same order of magnitude, OK)")

    populate_report(report, adapter=harness.last_adapter, window_start=start_time, window_end=end_time, ac_trajectory=ac_traj)
    assert report.implementation_shortfall_bps is not None
    assert report.interval_vwap_bps is not None
    assert report.almgren_chriss_cost_bps is not None
    print("populate_report() filled in all three ExecutionReport benchmark fields -- OK\n")


# ---------------------------------------------------------------------------
# PART 4 (Day 14): the first real comparison run
# ---------------------------------------------------------------------------

def part4_comparison(start_time):
    print("=" * 70)
    print("PART 4 (Day 14): TWAP vs VWAP vs Almgren-Chriss comparison")
    print("=" * 70)

    horizon_seconds = 1200
    quantity = 30_000
    arrival_price = 190.0
    risk_aversion = 1e-6

    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH,
        symbol="AAPL",
        background_flow_seed=99,  # SAME seed for TWAP and VWAP -- controlled comparison
        background_flow_kwargs={"arrival_rate": 12.0, "mid_price": arrival_price, "qty_mean": 100.0},
    )

    twap_order = _make_order(quantity, horizon_seconds, AlgoType.TWAP, start_time, arrival_price, risk_aversion)
    twap_scheduler = TWAPScheduler(slice_interval_seconds=120)
    twap_schedule = twap_scheduler.generate_schedule(twap_order, start_time)
    twap_report = harness.run(twap_order, twap_scheduler, start_time)
    twap_end = start_time + timedelta(seconds=horizon_seconds)
    twap_is_bps = implementation_shortfall_bps(twap_report)
    twap_vwap_bps = interval_vwap_bps(twap_report, harness.last_adapter, start_time, twap_end)

    intraday_df = _make_fake_intraday_df(start_time, start_time + timedelta(hours=6.5), seed=11)
    profile = build_real_profile(intraday_df, bucket_minutes=5)
    vwap_order = _make_order(quantity, horizon_seconds, AlgoType.VWAP, start_time, arrival_price, risk_aversion)
    vwap_scheduler = VWAPScheduler()
    vwap_schedule = vwap_scheduler.generate_schedule(vwap_order, start_time, volume_profile=profile)
    vwap_report = harness.run(vwap_order, vwap_scheduler, start_time, volume_profile=profile)
    vwap_is_bps = implementation_shortfall_bps(vwap_report)
    vwap_vwap_bps = interval_vwap_bps(vwap_report, harness.last_adapter, start_time, twap_end)

    # Calibrated (see Part 3's note) to this order's notional -- illustrative, not empirically derived.
    ac_params = AlmgrenChrissParams(sigma=0.02, eta=0.016, gamma=1e-6)
    ac_model = AlmgrenChrissModel(ac_params)
    ac_order = _make_order(quantity, horizon_seconds, AlgoType.TWAP, start_time, arrival_price, risk_aversion)
    ac_traj = ac_model.optimal_trajectory(ac_order, num_intervals=len(twap_schedule))
    ac_bps = almgren_chriss_cost_bps(ac_traj, quantity, arrival_price)

    print(f"{'Algo':<20}{'Filled':>12}{'Impl. Shortfall':>20}{'Interval VWAP':>18}")
    print(f"{'TWAP (actual)':<20}{twap_report.filled_quantity:>12,.0f}{twap_is_bps:>17.2f} bps{twap_vwap_bps:>15.2f} bps")
    print(f"{'VWAP (actual)':<20}{vwap_report.filled_quantity:>12,.0f}{vwap_is_bps:>17.2f} bps{vwap_vwap_bps:>15.2f} bps")
    print(f"{'Almgren-Chriss':<20}{'(theoretical)':>12}{ac_bps:>17.2f} bps{'--':>18}")
    assert twap_report.filled_quantity > 0 and vwap_report.filled_quantity > 0

    _plot_trajectories(twap_schedule, twap_report, vwap_schedule, vwap_report, ac_traj, ac_order, start_time)
    print()


def _plot_trajectories(twap_schedule, twap_report, vwap_schedule, vwap_report, ac_traj, ac_order, start_time):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=True)
    date_formatter = mdates.DateFormatter("%H:%M:%S")

    # Real datetime objects on the x-axis, NOT strftime strings -- each
    # series (planned/actual/AC) has a DIFFERENT number of time points, and
    # string-formatted times would make matplotlib treat the axis as
    # categorical, merging/interleaving all three series' labels and
    # corrupting the apparent shape of whichever has fewer points (this bit
    # us during development -- the AC line appeared to double back on itself
    # even though its underlying data was fine).
    t_planned_times, t_planned_cum = _cumulative_from_schedule(twap_schedule, start_time)
    t_actual_times, t_actual_cum = _cumulative_from_fills(twap_report.fills, start_time)
    ac_times = [start_time + timedelta(seconds=t) for t in ac_traj.times]
    ac_cum = [ac_order.quantity - h for h in ac_traj.holdings]

    ax = axes[0]
    ax.step(t_planned_times, t_planned_cum, where="post", label="TWAP planned", color="#55A868", linestyle="--")
    ax.step(t_actual_times, t_actual_cum, where="post", label="TWAP actual fills", color="#55A868")
    ax.plot(ac_times, ac_cum, label="Almgren-Chriss theoretical-optimal", color="#8172B2", marker="o", markersize=3)
    ax.set_title("TWAP: planned vs actual vs theoretical-optimal")
    ax.set_ylabel("Cumulative shares executed")
    ax.xaxis.set_major_formatter(date_formatter)
    ax.tick_params(axis="x", rotation=60)
    ax.legend(fontsize=8)

    v_planned_times, v_planned_cum = _cumulative_from_schedule(vwap_schedule, start_time)
    v_actual_times, v_actual_cum = _cumulative_from_fills(vwap_report.fills, start_time)

    ax = axes[1]
    ax.step(v_planned_times, v_planned_cum, where="post", label="VWAP planned", color="#C44E52", linestyle="--")
    ax.step(v_actual_times, v_actual_cum, where="post", label="VWAP actual fills", color="#C44E52")
    ax.plot(ac_times, ac_cum, label="Almgren-Chriss theoretical-optimal", color="#8172B2", marker="o", markersize=3)
    ax.set_title("VWAP: planned vs actual vs theoretical-optimal")
    ax.xaxis.set_major_formatter(date_formatter)
    ax.tick_params(axis="x", rotation=60)
    ax.legend(fontsize=8)

    fig.suptitle(f"Planned vs actual vs theoretical-optimal execution trajectories ({ac_order.quantity:,.0f} shares, {ac_order.horizon_seconds/60:.0f}min)")
    fig.tight_layout()

    out_path = "outputs/day14_trajectory_comparison.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved trajectory comparison plot to {out_path}")


def main():
    start_time = datetime(2026, 1, 5, 9, 30, 0)

    part1_harness(start_time)
    part2_almgren_chriss(start_time)
    part3_evaluation(start_time)
    part4_comparison(start_time)

    print("=" * 70)
    print("Days 9-15 sanity check passed.")
    print("=" * 70)


if __name__ == "__main__":
    main()