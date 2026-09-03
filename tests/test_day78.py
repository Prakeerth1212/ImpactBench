from __future__ import annotations
from datetime import datetime, timedelta
from core.models import Order, Side, AlgoType
from algos.twap import TWAPScheduler
from engine.adapter import MatchEngineAdapter
from engine.background_flow import BackgroundFlowGenerator
from core.clock import SimulationClock

MATCHENGINE_REPO_PATH = r"D:\Projects\MatchEngine"  # e.g. r"D:\Projects\MatchEngine" on Windows

def main():
    start_time = datetime(2026, 1, 5, 9, 30, 0)
    sim_duration = timedelta(minutes=5)
    end_time = start_time + sim_duration

    adapter = MatchEngineAdapter(MATCHENGINE_REPO_PATH)
    clock = SimulationClock(start_time=start_time)

    bids, asks = adapter.get_book_snapshot("AAPL")
    print(f"Book at t=0: {len(bids)} bid levels, {len(asks)} ask levels (should be empty)\n")
    assert len(bids) == 0 and len(asks) == 0
    flow = BackgroundFlowGenerator(adapter, symbol="AAPL", arrival_rate=5.0, mid_price=190.0, seed=42)
    flow.start(clock, end_time)

    samples = []

    def _sample():
        bids, asks = adapter.get_book_snapshot("AAPL")
        best_bid = bids[0][0] if bids else None
        best_ask = asks[0][0] if asks else None
        samples.append((clock.now, best_bid, best_ask))
        next_sample_time = clock.now + timedelta(seconds=30)
        if next_sample_time < end_time:
            clock.schedule(next_sample_time, _sample, label="book_sample")

    clock.schedule(start_time + timedelta(seconds=30), _sample, label="book_sample")

    clock.run_until(end_time)

    print(f"Background flow submitted {flow.orders_submitted} orders over {sim_duration.total_seconds():.0f}s")
    expected_roughly = 5.0 * sim_duration.total_seconds()
    print(f"  (expected roughly {expected_roughly:.0f} at arrival_rate=5.0/sec -- Poisson, so some variance is normal)\n")
    assert flow.orders_submitted > 0

    bids, asks = adapter.get_book_snapshot("AAPL")
    print(f"Book at end of background-flow run: {len(bids)} bid levels, {len(asks)} ask levels")
    print(f"  best bid={bids[0] if bids else None}, best ask={asks[0] if asks else None}\n")
    assert len(bids) > 0 or len(asks) > 0, "Expected real resting liquidity after background flow ran"

    order = Order(
        symbol="AAPL", side=Side.BUY, quantity=5_000, horizon_seconds=60,
        algo=AlgoType.TWAP, created_at=clock.now, arrival_price=190.0,
    )
    scheduler = TWAPScheduler(slice_interval_seconds=60)
    schedule = scheduler.generate_schedule(order, clock.now)
    fills = adapter.submit_child_order(schedule[0], order_type="market")
    total_filled = sum(f.quantity for f in fills)

    print(f"Submitted the SAME 5,000-share market BUY as Day 6's empty-book test")
    print(f"  Day 6 (no background flow): 0 fills")
    print(f"  Day 7-8 (with background flow): {len(fills)} fill(s), {total_filled} shares filled")
    assert total_filled > 0, "Expected at least partial fill now that the book has real liquidity"
    print("  Confirmed: background flow closes the empty-book gap.\n")

    _plot_book_evolution(samples)

    print("Day 7-8 sanity check passed.")

def _plot_book_evolution(samples) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    times = [s[0] for s in samples]
    best_bids = [s[1] for s in samples]
    best_asks = [s[2] for s in samples]

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot([t.strftime("%H:%M:%S") for t in times], best_bids, label="Best bid", color="#4C72B0", marker="o")
    ax.plot([t.strftime("%H:%M:%S") for t in times], best_asks, label="Best ask", color="#C44E52", marker="o")
    ax.set_title("Book best bid/ask over time (background flow populating from empty)")
    ax.set_ylabel("Price")
    ax.legend()
    ax.tick_params(axis="x", rotation=45)
    fig.tight_layout()

    out_path = "outputs/day7_8_book_evolution.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved book evolution plot to {out_path}")

if __name__ == "__main__":
    main()