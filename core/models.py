
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional
import uuid

class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"

class AlgoType(str, Enum):
    TWAP = "twap"
    VWAP = "vwap"
    POV = "pov"

def _new_id() -> str:
    return uuid.uuid4().hex[:12]

@dataclass
class Order:
    symbol: str
    side: Side
    quantity: float
    horizon_seconds: float
    algo: AlgoType
    order_id: str = field(default_factory=_new_id)
    created_at: Optional[datetime] = None
    arrival_price: Optional[float] = None  
    participation_rate: Optional[float] = None 
    risk_aversion: Optional[float] = None  # shared with Almgren-Chriss for apples-to-apples runs
    random_seed: Optional[int] = None

    def __post_init__(self):
        if self.quantity <= 0:
            raise ValueError(f"Order quantity must be positive, got {self.quantity}")
        if self.horizon_seconds <= 0:
            raise ValueError(f"horizon_seconds must be positive, got {self.horizon_seconds}")
        if self.algo == AlgoType.POV and self.participation_rate is None:
            raise ValueError("participation_rate is required when algo=POV")

@dataclass
class ChildOrder:
    parent_order_id: str
    symbol: str
    side: Side
    quantity: float
    scheduled_time: datetime
    child_order_id: str = field(default_factory=_new_id)

@dataclass
class Fill:
    parent_order_id: str
    child_order_id: str
    price: float
    quantity: float
    timestamp: datetime
    fill_id: str = field(default_factory=_new_id)

@dataclass
class ExecutionReport:
    order: Order
    fills: List[Fill] = field(default_factory=list)

    @property
    def filled_quantity(self) -> float:
        return sum(f.quantity for f in self.fills)

    @property
    def avg_fill_price(self) -> Optional[float]:
        if not self.fills:
            return None
        notional = sum(f.price * f.quantity for f in self.fills)
        return notional / self.filled_quantity

    @property
    def is_fully_filled(self) -> bool:
        return abs(self.filled_quantity - self.order.quantity) < 1e-9
    implementation_shortfall_bps: Optional[float] = None
    interval_vwap_bps: Optional[float] = None
    almgren_chriss_cost_bps: Optional[float] = None