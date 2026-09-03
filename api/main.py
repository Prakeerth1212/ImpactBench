"""
api/main.py

Day 18: POST /simulate -- runs one parent order through the full pipeline
(scheduler -> MatchEngine w/ background flow -> fills -> benchmarks) and
returns the result. This is a thin translation layer: it converts the
pydantic SimulateRequest into our own core.models.Order, picks the right
Scheduler/AdaptiveScheduler, calls the SAME SimulationHarness used by every
test since Day 9, then converts the ExecutionReport back into a pydantic
SimulateResponse. No simulation logic lives here -- if the sim behaves
differently through the API than through a direct harness.run() call,
that's a bug in this file, not a second implementation to keep in sync.

Configuration (MatchEngine repo path) comes from an environment variable
rather than being part of the request body -- it's a server-side filesystem
path, not something an API caller should be able to influence.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.cors import CORSMiddleware

from algos.pov import POVScheduler
from algos.twap import TWAPScheduler
from algos.vwap import VWAPScheduler
from api.schemas import SimulateRequest, SimulateResponse
from core.models import AlgoType, Order, Side
from data.volume_profile import get_volume_profile
from engine.harness import SimulationHarness
from evaluation.benchmarks import implementation_shortfall_bps, interval_vwap_bps

MATCHENGINE_REPO_PATH = os.environ.get("MATCHENGINE_REPO_PATH", "matchengine_src")

# Fixed simulation session anchor. A real deployment would likely take this
# as a request field (or derive it from wall-clock time); it's kept fixed
# here to bound scope -- every /simulate call runs against the same
# hypothetical trading session start.
SESSION_START = datetime(2026, 1, 5, 9, 30, 0)
SESSION_END = SESSION_START + timedelta(hours=6.5)

app = FastAPI(title="Execution Algo Simulator")

# Dev/demo-only CORS config: allows the dashboard/index.html file (opened
# directly in a browser, so it has no fixed origin, or served from any
# local static server) to call this API. allow_origins=["*"] is NOT a
# production-safe setting -- it's here specifically so a locally-run
# dashboard can reach a locally-run API during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dev-only CORS: the Day 22 dashboard is a static HTML file opened directly
# in a browser (file:// origin) or served from a different port than this
# API, so the browser's fetch() calls need CORS allowed. allow_origins=["*"]
# is fine for local development; a real deployment should restrict this to
# the dashboard's actual origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/simulate", response_model=SimulateResponse)
def simulate(req: SimulateRequest) -> SimulateResponse:
    order = Order(
        symbol=req.symbol,
        side=Side(req.side),
        quantity=req.quantity,
        horizon_seconds=req.horizon_seconds,
        algo=AlgoType(req.algo),
        created_at=SESSION_START,
        arrival_price=req.arrival_price,
        risk_aversion=req.risk_aversion,
        participation_rate=req.participation_rate,
    )

    harness = SimulationHarness(
        matchengine_repo_path=MATCHENGINE_REPO_PATH,
        symbol=req.symbol,
        background_flow_seed=req.background_flow_seed,
        background_flow_kwargs={
            "arrival_rate": req.background_flow_arrival_rate,
            "mid_price": req.arrival_price,
            "qty_mean": req.background_flow_qty_mean,
        },
    )

    volume_profile = None
    volume_profile_is_synthetic = None
    if req.algo == "vwap":
        # Bucket width must scale with the order's horizon, not use a fixed
        # default -- a 30-minute bucket against a 5-minute order horizon
        # leaves only ONE bucket inside the window (the one at t=0), which
        # makes VWAP dump the ENTIRE order as a single slice at the very
        # start of the simulation, before background flow has placed its
        # first order. That slice then hits a genuinely empty book and gets
        # zero fills -- a real bug found via the Day 19 integration test,
        # not a hypothetical one. Aiming for ~5 buckets across the horizon
        # keeps VWAP's slicing meaningful regardless of how short the order is.
        bucket_minutes = max(1, round((req.horizon_seconds / 60) / 5))
        # No real intraday data feed wired into this API -- ALWAYS synthetic
        # here, and disclosed via the response field below rather than hidden.
        volume_profile = get_volume_profile(
            None, SESSION_START, SESSION_END, bucket_minutes=bucket_minutes, allow_synthetic=True
        )
        volume_profile_is_synthetic = volume_profile.is_synthetic

    if req.algo == "twap":
        scheduler = TWAPScheduler(slice_interval_seconds=req.twap_slice_interval_seconds)
    elif req.algo == "vwap":
        scheduler = VWAPScheduler()
    elif req.algo == "pov":
        scheduler = POVScheduler(decision_interval_seconds=req.pov_decision_interval_seconds)
    else:
        raise HTTPException(status_code=400, detail=f"Unknown algo {req.algo!r}")

    try:
        report = harness.run(
            order, scheduler, SESSION_START,
            volume_profile=volume_profile,
            enable_background_flow=req.enable_background_flow,
        )
    except ValueError as e:
        # Validation-shaped errors from deeper in the stack (e.g. VWAP's
        # missing-profile guard, or POV's missing-participation-rate guard)
        # surface as 400s, not 500s -- they're caller mistakes, not server bugs.
        raise HTTPException(status_code=400, detail=str(e))

    is_bps = implementation_shortfall_bps(report)
    vwap_bps = None
    if harness.last_adapter is not None and report.fills:
        end_time = SESSION_START + timedelta(seconds=order.horizon_seconds)
        vwap_bps = interval_vwap_bps(report, harness.last_adapter, SESSION_START, end_time)

    return SimulateResponse(
        order_id=order.order_id,
        algo=req.algo,
        requested_quantity=order.quantity,
        filled_quantity=report.filled_quantity,
        is_fully_filled=report.is_fully_filled,
        avg_fill_price=report.avg_fill_price,
        num_fills=len(report.fills),
        implementation_shortfall_bps=is_bps,
        interval_vwap_bps=vwap_bps,
        volume_profile_is_synthetic=volume_profile_is_synthetic,
        fills=[
            {"timestamp": f.timestamp.isoformat(), "quantity": f.quantity, "price": f.price}
            for f in sorted(report.fills, key=lambda f: f.timestamp)
        ],
    )