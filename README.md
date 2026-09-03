# ImpactBench

Simulating TWAP, VWAP, and POV execution algorithms against a real limit order book, benchmarked against Almgren-Chriss theoretical-optimal execution cost.

## What this is

Large orders move the market if dropped in all at once. Trading desks slice them into smaller child orders and feed them in over time to reduce cost. ImpactBench builds that slicing logic for three execution algorithms, runs it against a real matching engine with realistic background order flow, and measures how the results compare to both a theoretical optimum and to each other.

It sits alongside [BackTester](#) (strategy research) and [MatchEngine](https://github.com/Prakeerth1212/MatchEngine) (market microstructure) as part of a signal → risk → execution pipeline.

## Algorithms

| Algorithm | Type | Behavior |
|---|---|---|
| **TWAP** | Pre-scheduled | Equal-quantity slices at equal time intervals |
| **VWAP** | Pre-scheduled | Slices sized by expected volume (real or explicitly-flagged synthetic profile) |
| **POV** | Adaptive | Reacts to realized market volume each decision interval; sizes clips as a participation rate of *other* participants' volume |

## Architecture

- **core/** — Order, Fill, ExecutionReport models; simulation clock; config
- **data/** — Historical OHLCV/volume loader; intraday volume profile (real or synthetic)
- **engine/** — MatchEngine adapter, background noise-trader flow, simulation harness
- **algos/** — Scheduler / AdaptiveScheduler interfaces + TWAP, VWAP, POV
- **impact/** — Almgren-Chriss theoretical-optimal cost model and trajectory solver
- **evaluation/** — Implementation shortfall (primary), interval VWAP (secondary), AC cost
- **api/** — FastAPI POST /simulate endpoint
- **dashboard/** — Standalone interactive dashboard (dashboard/index.html)
- **reports/** — Multi-algo, multi-size comparison report generator
- **tests/** — Consolidated sanity checks per project phase

## Key design points

- **The `Scheduler` / `AdaptiveScheduler` split** lets pre-scheduled algorithms (TWAP/VWAP) and reactive algorithms (POV) share one execution harness without forcing either into the wrong shape.
- **The MatchEngine adapter is the single integration seam** — background flow, POV's volume queries, and evaluation's trade-tape all go through it, so MatchEngine itself needed zero modifications.
- **POV excludes its own fills from its participation-rate calculation** (`get_market_trade_volume(..., exclude_own=True)`) — without this, POV would partly react to its own footprint, a real feedback-loop bug rather than a hypothetical one.
- **Implementation shortfall (Perold definition, arrival-price basis) is the primary evaluation metric**; interval VWAP is kept only as a secondary check.
- **The `/simulate` API is a thin translation layer**, not a second implementation — verified directly by running identical orders through the harness and through the API and confirming bit-identical results.

## Key finding

Across every order size tested, **POV consistently achieved the best implementation shortfall and the highest fill rate** of the three algorithms. This isn't incidental: POV sizes each clip to *currently available* liquidity, while TWAP and VWAP submit fixed-size slices on a fixed schedule regardless of book conditions.

## Getting started

**Prerequisites:** Python 3.12+, a local clone of [MatchEngine](https://github.com/Prakeerth1212/MatchEngine).

```bash
pip install pandas numpy matplotlib fastapi uvicorn pydantic sortedcontainers
```

Set the path to your MatchEngine clone (used by every script below):

```bash
# PowerShell
$env:MATCHENGINE_REPO_PATH = "path\to\MatchEngine"

# bash
export MATCHENGINE_REPO_PATH="path/to/MatchEngine"
```

**Run the full test suite:**

```bash
python -m tests.test_day1_core
python -m tests.test_day2_data
python -m tests.test_day3_algos
python -m tests.test_day4_vwap
python -m tests.test_day6_engine
python -m tests.test_day7_8_background_flow
python -m tests.test_days_9_to_15
python -m tests.test_days_16_to_22
```

**Generate the comparison report:**

```bash
python -m reports.generate_report
```

Outputs land in `reports/`: a results CSV, a shortfall-by-algo-and-size bar chart, and a planned-vs-actual-vs-theoretical trajectory chart.

**Run the API + dashboard:**

```bash
uvicorn api.main:app --reload
```

Then open `dashboard/index.html` directly in a browser — it's a single self-contained file (React via CDN, no build step) that talks to `http://localhost:8000`.

## Known limitations

- Background order flow liquidity is a fixed synthetic Poisson process, not calibrated to any real instrument's average daily volume — larger orders see disproportionately worse fill rates as a result.
- Almgren-Chriss parameters (`sigma`, `eta`, `gamma`) are illustrative, tuned to be the right order of magnitude relative to simulated costs — not empirically derived from real market impact data.
- Implementation shortfall is computed on filled shares only; unfilled remainder's opportunity cost (per Perold's full definition) isn't modeled.
- VWAP's volume profile is a simple parametric U-shape when synthetic, not derived from any real stock's actual intraday pattern.
- The background flow generator's `arrival_rate` parameter couples liquidity and synthetic price volatility (its random-walk price step fires once per order arrival) — tune `qty_mean` instead of `arrival_rate` when you want to add liquidity without also adding price noise.

## Credits

- [MatchEngine](https://github.com/Prakeerth1212/MatchEngine) — the underlying limit order book engine this project simulates against.
- Almgren, R. & Chriss, N. (2000/2001), *Optimal Execution of Portfolio Transactions* — the theoretical model implemented in `impact/almgren_chriss.py`.
