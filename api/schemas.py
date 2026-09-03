"""
api/schemas.py

Day 18: request/response schemas for POST /simulate. These are deliberately
SEPARATE from core.models' plain dataclasses (Order, ExecutionReport, etc.)
-- pydantic validation belongs at the API boundary, not inside the
simulation core, which has no reason to depend on pydantic at all.

The participation_rate field exists here from the start (per the original
project design note: "the /simulate API schema is designed up front to
include a participation-rate parameter, so POV does not require a breaking
schema change later") -- it's simply optional/unused for TWAP and VWAP
requests.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class SimulateRequest(BaseModel):
    symbol: str
    side: Literal["buy", "sell"]
    quantity: float = Field(gt=0)
    horizon_seconds: float = Field(gt=0)
    algo: Literal["twap", "vwap", "pov"]
    arrival_price: float = Field(gt=0)

    risk_aversion: Optional[float] = None
    participation_rate: Optional[float] = Field(default=None, gt=0, le=1)

    # Algo-specific tuning, all optional with sensible defaults
    twap_slice_interval_seconds: float = 60.0
    pov_decision_interval_seconds: float = 30.0

    # Background flow (Day 7-8) -- always enabled unless explicitly turned off,
    # since an empty book is a known, documented gap (Day 6/7-8), not a
    # sensible default for API consumers who just want a realistic sim.
    enable_background_flow: bool = True
    background_flow_seed: Optional[int] = None
    background_flow_arrival_rate: float = 10.0
    background_flow_qty_mean: float = 50.0

    @model_validator(mode="after")
    def _check_pov_requires_participation_rate(self):
        if self.algo == "pov" and self.participation_rate is None:
            raise ValueError("participation_rate is required when algo='pov'")
        return self


class SimulateResponse(BaseModel):
    order_id: str
    algo: str
    requested_quantity: float
    filled_quantity: float
    is_fully_filled: bool
    avg_fill_price: Optional[float]
    num_fills: int

    implementation_shortfall_bps: Optional[float]
    interval_vwap_bps: Optional[float]

    # Disclosed explicitly, never silently -- see Day 2/4's guardrail against
    # VWAP running on an unflagged synthetic volume profile. The API has no
    # real intraday data feed wired in, so VWAP requests ALWAYS get a
    # synthetic profile; this field is how a caller finds that out.
    volume_profile_is_synthetic: Optional[bool] = None