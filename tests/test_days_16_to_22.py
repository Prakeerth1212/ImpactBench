from __future__ import annotations
import os
from datetime import datetime, timedelta
os.environ.setdefault("MATCHENGINE_REPO_PATH", "D:\Projects\MatchEngine")
from core.models import Order, Side, AlgoType, ChildOrder
from algos.pov import POVScheduler
from algos.twap import TWAPScheduler
from engine.adapter import MatchEngineAdapter
from engine.harness import SimulationHarness
MATCHENGINE_REPO_PATH = os.environ["MATCHENGINE_REPO_PATH"]

def part1_pov():
    print("=" * 70)
    print("PART 1 (Day 16-17): POV -- self-feedback guard + adaptive behavior")
    print("=" * 70)

    adapter = MatchEngineAdapter(MATCHENGINE_REPO_PATH)
    t0 = datetime(2026, 1, 5, 9, 30, 0)

    seed_sell = adapter.Order(side=adapter.OrderSide.SELL, order_type=adapter.OrderType.LIMIT, quantity=500, price=190.10, symbol="AAPL")
    adapter.submit_raw_order(seed_sell, timestamp=t0)
    seed_buy = adapter.Order(side=adapter.OrderSide.BUY, order_type=adapter.OrderType.LIMIT, quantity=500, price=189.90, symbol="AAPL")
    adapter.submit_raw_order(seed_buy, timestamp=t0)
    other_order = adapter.Order(side=adapter.OrderSide.BUY, order_type=adapter.OrderType.MARKET, quantity=200, symbol="AAPL")
    adapter.submit_raw_order(other_order, timestamp=t0 + timedelta(seconds=1))
    our_child = ChildOrder(parent_order_id="test_parent", symbol="AAPL", side=Side.BUY, quantity=100, scheduled_time=t0 + timedelta(seconds=2))
    adapter.submit_child_order(our_child, order_type="market")

    vol_excl = adapter.get_market_trade_volume("AAPL", t0, t0 + timedelta(seconds=5), exclude_own=True)
    vol_incl = adapter.get_market_trade_volume("AAPL", t0, t0 + timedelta(seconds=5), exclude_own=False)
    assert vol_incl > vol_excl
    assert vol_excl == 200, f"Expected exactly the other participant's 200 shares, got {vol_excl}"
    print(f"Self-feedback guard: excl_own={vol_excl}, incl_own={vol_incl} -- OK")

    decisions = []
    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH, symbol="AAPL",
        background_flow_seed=55, background_flow_kwargs={"arrival_rate": 10.0, "mid_price": 190.0, "qty_mean": 70.0},
    )
    order = Order(
        symbol="AAPL", side=Side.BUY, quantity=10_000, horizon_seconds=900,
        algo=AlgoType.POV, created_at=t0, arrival_price=190.0, participation_rate=0.15,
    )
    pov = POVScheduler(decision_interval_seconds=30, on_decision=lambda ws, we, mv, tq, fn: decisions.append((mv, tq)))
    report = harness.run(order, pov, t0)
    assert report.filled_quantity > 0

    uncapped = [(mv, tq) for mv, tq in decisions if mv > 0 and tq < order.quantity * 0.9]
    ratios = [tq / mv for mv, tq in uncapped]
    avg_ratio = sum(ratios) / len(ratios) if ratios else 0
    assert abs(avg_ratio - order.participation_rate) < 0.01, f"ratio {avg_ratio} should track participation_rate {order.participation_rate}"
    print(f"POV clip sizing ratio {avg_ratio:.3f} vs participation_rate {order.participation_rate} -- OK\n")


def part2_api():
    print("=" * 70)
    print("PART 2 (Day 18-19): API schema validation + integration pass")
    print("=" * 70)

    from fastapi.testclient import TestClient
    from api.main import app
    client = TestClient(app)

    r = client.get("/health")
    assert r.status_code == 200
    print(f"GET /health -> {r.status_code}")

    bad_pov = {"symbol": "AAPL", "side": "buy", "quantity": 5000, "horizon_seconds": 300, "algo": "pov", "arrival_price": 190.0}
    r = client.post("/simulate", json=bad_pov)
    assert r.status_code == 422
    print("POV without participation_rate -> 422 (correctly rejected)")

    common = {
        "symbol": "AAPL", "side": "buy", "quantity": 8000, "horizon_seconds": 300,
        "arrival_price": 190.0, "risk_aversion": 1e-6,
        "background_flow_seed": 123, "background_flow_arrival_rate": 10.0, "background_flow_qty_mean": 60.0,
    }

    r = client.post("/simulate", json={**common, "algo": "twap"})
    assert r.status_code == 200, r.text
    twap_resp = r.json()
    assert twap_resp["filled_quantity"] > 0
    print(f"TWAP via API: filled {twap_resp['filled_quantity']:.0f}/{twap_resp['requested_quantity']:.0f}")

    r = client.post("/simulate", json={**common, "algo": "vwap"})
    assert r.status_code == 200, r.text
    vwap_resp = r.json()
    assert vwap_resp["filled_quantity"] > 0
    assert vwap_resp["volume_profile_is_synthetic"] is True, "API has no real feed -- must disclose synthetic=True"
    print(f"VWAP via API: filled {vwap_resp['filled_quantity']:.0f}/{vwap_resp['requested_quantity']:.0f}, synthetic disclosed correctly")

    r = client.post("/simulate", json={**common, "algo": "pov", "participation_rate": 0.15})
    assert r.status_code == 200, r.text
    pov_resp = r.json()
    assert pov_resp["filled_quantity"] > 0
    print(f"POV via API: filled {pov_resp['filled_quantity']:.0f}/{pov_resp['requested_quantity']:.0f}")

    r = client.post("/simulate", json={**common, "algo": "pov", "participation_rate": 1.5})
    assert r.status_code == 422
    print("participation_rate=1.5 -> 422 (correctly rejected)\n")


def part3_report():
    print("=" * 70)
    print("PART 3 (Day 20-21): report generation artifacts")
    print("=" * 70)

    import pandas as pd

    csv_path = "reports/shortfall_by_algo_and_size.csv"
    bar_path = "reports/shortfall_by_algo_and_size.png"
    traj_path = "reports/trajectory_comparison_representative.png"

    for path in (csv_path, bar_path, traj_path):
        assert os.path.isfile(path), f"Expected report artifact missing: {path} -- run `python -m reports.generate_report` first"

    df = pd.read_csv(csv_path)
    assert len(df) == 9, f"Expected 3 algos x 3 sizes = 9 rows, got {len(df)}"
    assert set(df["algo"].unique()) == {"TWAP", "VWAP", "POV"}
    print(f"Report table: {len(df)} rows, algos={sorted(df['algo'].unique())}, sizes={sorted(df['order_size'].unique())}")
    print("All report artifacts present and well-formed -- OK\n")


def part4_wrapup():
    print("=" * 70)
    print("PART 4 (Day 22): direct harness vs. API agreement check")
    print("=" * 70)

    from fastapi.testclient import TestClient
    from api.main import app
    client = TestClient(app)

    start_time = datetime(2026, 1, 5, 9, 30, 0)
    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH, symbol="AAPL",
        background_flow_seed=777, background_flow_kwargs={"arrival_rate": 10.0, "mid_price": 190.0, "qty_mean": 60.0},
    )
    order = Order(
        symbol="AAPL", side=Side.BUY, quantity=6000, horizon_seconds=300,
        algo=AlgoType.TWAP, created_at=start_time, arrival_price=190.0, risk_aversion=1e-6,
    )
    scheduler = TWAPScheduler(slice_interval_seconds=120)
    direct_report = harness.run(order, scheduler, start_time)

    api_req = {
        "symbol": "AAPL", "side": "buy", "quantity": 6000, "horizon_seconds": 300,
        "algo": "twap", "arrival_price": 190.0, "risk_aversion": 1e-6,
        "background_flow_seed": 777, "background_flow_arrival_rate": 10.0, "background_flow_qty_mean": 60.0,
        "twap_slice_interval_seconds": 120,
    }
    r = client.post("/simulate", json=api_req)
    assert r.status_code == 200, r.text
    api_resp = r.json()

    print(f"Direct harness: filled {direct_report.filled_quantity:.0f}")
    print(f"Via API:        filled {api_resp['filled_quantity']:.0f}")
    assert abs(direct_report.filled_quantity - api_resp["filled_quantity"]) < 1e-6, (
        "Same order/seed/params through the harness directly vs. through the API "
        "should produce IDENTICAL results -- the API is a thin translation layer, "
        "not a second implementation of the simulation logic"
    )
    print("Confirmed: API produces identical results to calling the harness directly -- no drift between the two paths\n")


def main():
    part1_pov()
    part2_api()
    part3_report()
    part4_wrapup()

    print("=" * 70)
    print("Days 16-22 sanity check passed.")
    print("=" * 70)


if __name__ == "__main__":
    main()