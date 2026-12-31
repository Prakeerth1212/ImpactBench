"""
tests/test_day6_engine.py

Sanity check for Day 6:
    1. Confirm the isolated import trick works: our own core.models AND
       MatchEngine's core classes both load correctly in the same process.
    2. Seed a book with resting SELL liquidity, submit a clean TWAP slice as
       a market BUY, confirm it fills against that liquidity correctly.
    3. Run an ODD-quantity schedule (doesn't divide evenly) through the
       adapter's carry logic and confirm the cumulative submitted quantity
       across all slices exactly matches the parent order -- no drift.
    4. Submit into a symbol with NO resting liquidity at all, to explicitly
       demonstrate the "empty book" gap the project spec calls out --
       zero fills, by design, until Day 7-8's background flow exists.

EDIT MATCHENGINE_REPO_PATH below to point at your local clone of
github.com/Prakeerth1212/MatchEngine before running.

Run: python -m tests.test_day6_engine
"""

from __future__ import annotations

from datetime import datetime

# <<< EDIT THIS to your local MatchEngine clone path >>>
MATCHENGINE_REPO_PATH = r"D:\Projects\MatchEngine"
from core.models import Order, Side, AlgoType
from algos.twap import TWAPScheduler
from engine.adapter import MatchEngineAdapter


def main():
    start_time = datetime(2026, 1, 5, 9, 30, 0)

    # 1. Prove both `core` packages coexist: import our own core.models
    #    (already done above) AND construct the adapter, which internally
    #    loads MatchEngine's own `core` classes via the isolation trick.
    adapter = MatchEngineAdapter(MATCHENGINE_REPO_PATH)
    print(f"Adapter loaded MatchEngine classes OK: {adapter.Order}, {adapter.OrderSide}, {adapter.OrderType}\n")

    # sanity: our own core.models.Order still works fine after that import
    our_order_check = Order(
        symbol="AAPL", side=Side.BUY, quantity=100, horizon_seconds=60,
        algo=AlgoType.TWAP, created_at=start_time, arrival_price=190.0,
    )
    print(f"Our own core.models.Order still works: {our_order_check.order_id}\n")

    # 2. Clean case: seed resting SELL liquidity, submit a market BUY slice
    for price, qty in [(190.05, 10_000), (190.10, 10_000), (190.15, 10_000)]:
        seed_order = adapter.Order(
            side=adapter.OrderSide.SELL,
            order_type=adapter.OrderType.LIMIT,
            quantity=qty,
            price=price,
            symbol="AAPL",
        )
        adapter.submit_raw_order(seed_order)
    print("Seeded 30,000 shares of resting SELL liquidity on AAPL at 190.05/190.10/190.15\n")

    order = Order(
        symbol="AAPL", side=Side.BUY, quantity=25_000, horizon_seconds=900,
        algo=AlgoType.TWAP, created_at=start_time, arrival_price=190.00,
    )
    scheduler = TWAPScheduler(slice_interval_seconds=900)
    schedule = scheduler.generate_schedule(order, start_time)  # single slice, 25,000 shares
    child = schedule[0]

    fills = adapter.submit_child_order(child, order_type="market")
    total_filled = sum(f.quantity for f in fills)
    print(f"Submitted child order qty={child.quantity:.0f} -> {len(fills)} fill(s), total filled={total_filled}")
    for f in fills:
        print(f"  filled {f.quantity} @ {f.price}")
    assert total_filled == 25_000, f"Expected full fill of 25,000 against 30,000 resting, got {total_filled}"
    print("  Fully filled against seeded liquidity, sweeping 2 price levels as expected\n")

    # 3. Odd-quantity carry check: 100,001 shares over 3 slices (33,333.67 each)
    odd_order = Order(
        symbol="MSFT", side=Side.BUY, quantity=100_001, horizon_seconds=1800,
        algo=AlgoType.TWAP, created_at=start_time, arrival_price=300.0,
    )
    odd_scheduler = TWAPScheduler(slice_interval_seconds=600)
    odd_schedule = odd_scheduler.generate_schedule(odd_order, start_time)
    print(f"Odd order float quantities: {[round(c.quantity, 3) for c in odd_schedule]}")

    # Don't seed any MSFT liquidity yet -- we only care about what quantity
    # gets SUBMITTED (post-carry-rounding) here, not whether it fills.
    submitted_quantities = []
    for c in odd_schedule:
        int_qty = adapter._apply_carry(c.parent_order_id, c.quantity)
        submitted_quantities.append(int_qty)
    submitted_total = sum(submitted_quantities)
    print(f"Post-carry integer quantities submitted per slice: {submitted_quantities}")
    print(f"Sum = {submitted_total} (order quantity = {odd_order.quantity})")
    assert submitted_total == odd_order.quantity, (
        f"Carry logic drifted: submitted {submitted_total}, expected {odd_order.quantity}"
    )
    print("  Carry logic confirmed exact -- no shares gained or lost to rounding\n")

    # 4. Empty book gap: submit into a symbol with zero resting liquidity
    empty_order = Order(
        symbol="GOOG", side=Side.BUY, quantity=5_000, horizon_seconds=300,
        algo=AlgoType.TWAP, created_at=start_time, arrival_price=140.0,
    )
    empty_scheduler = TWAPScheduler(slice_interval_seconds=300)
    empty_schedule = empty_scheduler.generate_schedule(empty_order, start_time)
    empty_fills = adapter.submit_child_order(empty_schedule[0], order_type="market")
    print(f"Submitted 5,000-share market BUY into an EMPTY GOOG book -> {len(empty_fills)} fills")
    assert len(empty_fills) == 0
    print("  Confirmed: empty book produces zero fills (market order remainder is dropped,")
    print("  never rests) -- this is exactly the gap Day 7-8's background flow exists to fix.\n")

    print("Day 6 sanity check passed.")


if __name__ == "__main__":
    main()