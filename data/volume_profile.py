from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List
import numpy as np
import pandas as pd

class VolumeProfileError(Exception):
    pass
@dataclass
class IntradayVolumeProfile:
    bucket_starts: List[datetime]      # start time of each bucket, covering the session
    bucket_minutes: int                # width of each bucket
    weights: np.ndarray                # fraction of daily volume per bucket; sums to ~1.0
    is_synthetic: bool
    source: str                        # human-readable provenance, e.g. "intraday_volume.csv" or "synthetic_u_shape"

    def __post_init__(self):
        if len(self.bucket_starts) != len(self.weights):
            raise ValueError("bucket_starts and weights must be the same length")
        total = self.weights.sum()
        if not np.isclose(total, 1.0, atol=1e-6):
            raise ValueError(f"weights must sum to 1.0, got {total}")

    def weight_for_window(self, window_start: datetime, window_end: datetime) -> float:
        total = 0.0
        for start, w in zip(self.bucket_starts, self.weights):
            if window_start <= start < window_end:
                total += w
        return total


def build_real_profile(intraday_df: pd.DataFrame, bucket_minutes: int = 30) -> IntradayVolumeProfile:
    if intraday_df.empty:
        raise VolumeProfileError("Cannot build a real profile from an empty intraday DataFrame")

    df = intraday_df.copy()
    df["bucket"] = df["timestamp"].dt.floor(f"{bucket_minutes}min")
    grouped = df.groupby("bucket")["volume"].sum().sort_index()

    total_volume = grouped.sum()
    if total_volume <= 0:
        raise VolumeProfileError("Total intraday volume is zero or negative -- cannot normalize into weights")

    weights = (grouped / total_volume).to_numpy()
    bucket_starts = list(grouped.index.to_pydatetime())

    return IntradayVolumeProfile(
        bucket_starts=bucket_starts,
        bucket_minutes=bucket_minutes,
        weights=weights,
        is_synthetic=False,
        source="real_intraday_volume",
    )

def build_synthetic_profile(
    session_start: datetime,
    session_end: datetime,
    bucket_minutes: int = 30,
    u_shape_strength: float = 2.0,
) -> IntradayVolumeProfile:
    if session_end <= session_start:
        raise ValueError("session_end must be after session_start")

    n_buckets = int((session_end - session_start) / timedelta(minutes=bucket_minutes))
    if n_buckets < 1:
        raise ValueError("Session is too short for the given bucket_minutes")
    bucket_starts = [session_start + timedelta(minutes=bucket_minutes * i) for i in range(n_buckets)]
    x = np.linspace(-1, 1, n_buckets)
    raw = 1.0 + u_shape_strength * (x ** 2)
    weights = raw / raw.sum()

    return IntradayVolumeProfile(
        bucket_starts=bucket_starts,
        bucket_minutes=bucket_minutes,
        weights=weights,
        is_synthetic=True,
        source="synthetic_u_shape",
    )

def get_volume_profile(
    intraday_df: pd.DataFrame | None,
    session_start: datetime,
    session_end: datetime,
    bucket_minutes: int = 30,
    allow_synthetic: bool = False,
) -> IntradayVolumeProfile:
    if intraday_df is not None and not intraday_df.empty:
        return build_real_profile(intraday_df, bucket_minutes=bucket_minutes)

    if allow_synthetic:
        return build_synthetic_profile(session_start, session_end, bucket_minutes=bucket_minutes)

    raise VolumeProfileError("No real intraday volume data available and allow_synthetic=False. ""VWAP scheduling requires either real intraday/tick volume or an ""explicit opt-in to a synthetic profile -- refusing to proceed silently.")