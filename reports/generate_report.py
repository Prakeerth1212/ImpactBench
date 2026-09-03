from __future__ import annotations
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
from algos.pov import POVScheduler
from algos.twap import TWAPScheduler
from algos.vwap import VWAPScheduler
from core.models import AlgoType, Order, Side
from data.volume_profile import build_real_profile
from engine.harness import SimulationHarness
from evaluation.benchmarks import almgren_chriss_cost_bps, implementation_shortfall_bps
from impact.almgren_chriss import AlmgrenChrissModel, AlmgrenChrissParams

MATCHENGINE_REPO_PATH = r"D:\Projects\MatchEngine"

ORDER_SIZES = [10_000, 30_000, 60_000]
HORIZON_SECONDS = 1200  # 20 minutes
ARRIVAL_PRICE = 190.0
RISK_AVERSION = 1e-6
PARTICIPATION_RATE = 0.15


def _make_fake_intraday_df(session_start: datetime, session_end: datetime, seed: int) -> pd.DataFrame:
    minutes = int((session_end - session_start) / timedelta(minutes=1))
    timestamps = [session_start + timedelta(minutes=i) for i in range(minutes)]
    x = np.linspace(-1, 1, minutes)
    base_volume = 50_000 * (1.0 + 1.8 * x**2)
    noise = np.random.default_rng(seed).normal(0, 3000, size=minutes)
    volume = np.clip(base_volume + noise, 1000, None)
    return pd.DataFrame({"timestamp": timestamps, "volume": volume})


def _make_order(quantity, algo, start_time) -> Order:
    return Order(
        symbol="AAPL", side=Side.BUY, quantity=quantity, horizon_seconds=HORIZON_SECONDS,
        algo=algo, created_at=start_time, arrival_price=ARRIVAL_PRICE,
        risk_aversion=RISK_AVERSION,
        participation_rate=PARTICIPATION_RATE if algo == AlgoType.POV else None,
    )


def _run_all_algos_for_size(quantity: float, start_time: datetime, seed: int):
    """Runs TWAP, VWAP, POV at one order size, same background flow seed across all three."""
    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH,
        symbol="AAPL",
        background_flow_seed=seed,
        background_flow_kwargs={"arrival_rate": 12.0, "mid_price": ARRIVAL_PRICE, "qty_mean": 100.0},
    )

    results = {}

    twap_order = _make_order(quantity, AlgoType.TWAP, start_time)
    twap_scheduler = TWAPScheduler(slice_interval_seconds=120)
    twap_schedule = twap_scheduler.generate_schedule(twap_order, start_time)
    twap_report = harness.run(twap_order, twap_scheduler, start_time)
    results["TWAP"] = {
        "report": twap_report, "schedule": twap_schedule,
        "is_bps": implementation_shortfall_bps(twap_report),
    }

    intraday_df = _make_fake_intraday_df(start_time, start_time + timedelta(hours=6.5), seed=seed)
    profile = build_real_profile(intraday_df, bucket_minutes=5)
    vwap_order = _make_order(quantity, AlgoType.VWAP, start_time)
    vwap_scheduler = VWAPScheduler()
    vwap_schedule = vwap_scheduler.generate_schedule(vwap_order, start_time, volume_profile=profile)
    vwap_report = harness.run(vwap_order, vwap_scheduler, start_time, volume_profile=profile)
    results["VWAP"] = {
        "report": vwap_report, "schedule": vwap_schedule,
        "is_bps": implementation_shortfall_bps(vwap_report),
    }

    pov_order = _make_order(quantity, AlgoType.POV, start_time)
    pov_scheduler = POVScheduler(decision_interval_seconds=60)
    pov_report = harness.run(pov_order, pov_scheduler, start_time)
    results["POV"] = {
        "report": pov_report, "schedule": None,  # POV has no upfront "planned" schedule -- see algos/pov.py
        "is_bps": implementation_shortfall_bps(pov_report),
    }

    return results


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


def main():
    start_time = datetime(2026, 1, 5, 9, 30, 0)

    all_rows = []
    per_size_results = {}

    for i, size in enumerate(ORDER_SIZES):
        seed = 1000 + i  # distinct seed per size, but SHARED across the 3 algos at that size
        print(f"Running all 3 algos at size {size:,}...")
        results = _run_all_algos_for_size(size, start_time, seed)
        per_size_results[size] = results

        for algo_name, data in results.items():
            report = data["report"]
            all_rows.append({
                "order_size": size,
                "algo": algo_name,
                "filled_quantity": report.filled_quantity,
                "fill_rate": report.filled_quantity / size,
                "implementation_shortfall_bps": data["is_bps"],
            })

    df = pd.DataFrame(all_rows)
    print("\n" + df.to_string(index=False, float_format=lambda x: f"{x:,.2f}"))

    csv_path = "reports/shortfall_by_algo_and_size.csv"
    df.to_csv(csv_path, index=False)
    print(f"\nSaved results table to {csv_path}")

    _plot_shortfall_bar_chart(df)
    _plot_trajectory_for_representative_size(per_size_results, ORDER_SIZES[1], start_time)  # middle size

    print("\nDays 20-21 report generation complete.")


def _plot_shortfall_bar_chart(df: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    algos = ["TWAP", "VWAP", "POV"]
    sizes = sorted(df["order_size"].unique())
    x = np.arange(len(sizes))
    width = 0.25

    fig, ax = plt.subplots(figsize=(8, 5))
    colors = {"TWAP": "#55A868", "VWAP": "#C44E52", "POV": "#4C72B0"}
    for i, algo in enumerate(algos):
        vals = [df[(df.order_size == s) & (df.algo == algo)]["implementation_shortfall_bps"].iloc[0] for s in sizes]
        ax.bar(x + (i - 1) * width, vals, width, label=algo, color=colors[algo])

    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{s:,}" for s in sizes])
    ax.set_xlabel("Order size (shares)")
    ax.set_ylabel("Implementation shortfall (bps)")
    ax.set_title("Implementation shortfall by algo and order size")
    ax.legend()
    fig.tight_layout()

    out_path = "reports/shortfall_by_algo_and_size.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved shortfall bar chart to {out_path}")


def _plot_trajectory_for_representative_size(per_size_results, size, start_time):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    results = per_size_results[size]
    order = results["TWAP"]["report"].order  # just for quantity/horizon/risk_aversion

    # Almgren-Chriss theoretical, same order shape as this size's TWAP order.
    # Calibration note: same as Day 13/14 -- illustrative, tuned for order of
    # magnitude, not empirically derived.
    ac_params = AlmgrenChrissParams(sigma=0.02, eta=0.016 * (size / 30_000), gamma=1e-6 * (size / 30_000))
    ac_model = AlmgrenChrissModel(ac_params)
    num_intervals = len(results["TWAP"]["schedule"])
    ac_traj = ac_model.optimal_trajectory(order, num_intervals=num_intervals)
    ac_times = [start_time + timedelta(seconds=t) for t in ac_traj.times]
    ac_cum = [order.quantity - h for h in ac_traj.holdings]

    fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=True)
    date_formatter = mdates.DateFormatter("%H:%M:%S")

    for ax, algo_name, color in [(axes[0], "TWAP", "#55A868"), (axes[1], "VWAP", "#C44E52")]:
        schedule = results[algo_name]["schedule"]
        report = results[algo_name]["report"]
        planned_times, planned_cum = _cumulative_from_schedule(schedule, start_time)
        actual_times, actual_cum = _cumulative_from_fills(report.fills, start_time)

        ax.step(planned_times, planned_cum, where="post", label=f"{algo_name} planned", color=color, linestyle="--")
        ax.step(actual_times, actual_cum, where="post", label=f"{algo_name} actual fills", color=color)
        ax.plot(ac_times, ac_cum, label="Almgren-Chriss theoretical-optimal", color="#8172B2", marker="o", markersize=3)
        ax.set_title(f"{algo_name} ({size:,} shares)")
        ax.xaxis.set_major_formatter(date_formatter)
        ax.tick_params(axis="x", rotation=60)
        ax.legend(fontsize=8)

    axes[0].set_ylabel("Cumulative shares executed")
    fig.suptitle(f"Planned vs actual vs theoretical-optimal trajectories ({size:,} shares, representative size)")
    fig.tight_layout()

    out_path = "reports/trajectory_comparison_representative.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved representative trajectory plot to {out_path}")


if __name__ == "__main__":
    main()