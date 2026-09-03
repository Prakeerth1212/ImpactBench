from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, Optional
from core.models import AlgoType, Side

@dataclass
class SimulationConfig:
    symbol: str
    side: Side
    quantity: float
    horizon_seconds: float
    algo: AlgoType
    participation_rate: Optional[float] = None     # required for POV
    risk_aversion: Optional[float] = None           # shared with Almgren-Chriss
    use_synthetic_volume_profile: bool = False      # False = require real intraday volume for VWAP
    random_seed: Optional[int] = None
    noise_flow_enabled: bool = True
    noise_flow_arrival_rate: float = 1.0  # Poisson lambda, orders per second

    def __post_init__(self):
        if self.algo == AlgoType.POV and self.participation_rate is None:
            raise ValueError("participation_rate is required in config when algo=POV")
        if self.algo == AlgoType.VWAP and not self.use_synthetic_volume_profile:
            pass

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "SimulationConfig":
        raw = dict(raw)  # don't mutate caller's dict
        raw["side"] = Side(raw["side"])
        raw["algo"] = AlgoType(raw["algo"])
        return cls(**raw)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "SimulationConfig":
        import yaml
        with open(path, "r") as f:
            raw = yaml.safe_load(f)
        return cls.from_dict(raw)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["side"] = self.side.value
        d["algo"] = self.algo.value
        return d