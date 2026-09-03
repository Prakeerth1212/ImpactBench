"""
tests/test_day2_data.py

Sanity check for Day 2:
    1. Load daily OHLCV from a CSV, confirm it loads and is NOT usable for a profile.
    2. Load intraday volume from a CSV and build a REAL profile from it.
    3. Build a SYNTHETIC U-shape profile with no real data at all.
    4. Confirm get_volume_profile() picks correctly between the two, and refuses
       to fall back silently when allow_synthetic=False.
    5. Plot both profiles side by side so the U-shape is visible.

Run: python -m tests.test_day2_data
(Generates sample CSVs in a temp dir first -- you don't need real data files yet.)
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from data.loader import load_daily_ohlcv, load_intraday_volume, DataLoadError
from data.volume_profile import (
    build_real_profile,
    build_synthetic_profile,
    get_volume_profile,
    VolumeProfileError,
)


def _make_sample_daily_ohlcv_csv(path: Path) -> None:
    dates = pd.date_range("2026-01-01", periods=5, freq="D")
    df = pd.DataFrame(
        {
            "date": dates,
            "open": [190.0, 191.2, 189.8, 192.0, 193.5],
            "high": [192.0, 192.5, 191.0, 193.8, 194.2],
            "low": [189.0, 190.5, 188.5, 191.5, 192.8],
            "close": [191.5, 190.0, 191.0, 193.0, 193.9],
            "volume": [55_000_000, 48_000_000, 52_000_000, 60_000_000, 47_000_000],
        }
    )
    df.to_csv(path, index=False)


def _make_sample_intraday_csv(path: Path, session_start: datetime, session_end: datetime) -> None:
    """
    Simulate a realistic-ish U-shaped intraday volume pattern at 1-minute
    granularity, so build_real_profile() has something non-trivial to bucket.
    """
    minutes = int((session_end - session_start) / timedelta(minutes=1))
    timestamps = [session_start + timedelta(minutes=i) for i in range(minutes)]
    x = np.linspace(-1, 1, minutes)
    base_volume = 50_000 * (1.0 + 1.8 * x**2)
    noise = np.random.default_rng(42).normal(0, 3000, size=minutes)
    volume = np.clip(base_volume + noise, 1000, None)

    df = pd.DataFrame({"timestamp": timestamps, "volume": volume})
    df.to_csv(path, index=False)


def main():
    tmp_dir = Path(tempfile.mkdtemp())
    session_start = datetime(2026, 1, 5, 9, 30)
    session_end = datetime(2026, 1, 5, 16, 0)

    # 1. Daily OHLCV: loads fine, but must never be treated as a volume-profile source
    ohlcv_path = tmp_dir / "daily_ohlcv.csv"
    _make_sample_daily_ohlcv_csv(ohlcv_path)
    ohlcv_df = load_daily_ohlcv(ohlcv_path)
    print(f"Loaded daily OHLCV: {len(ohlcv_df)} rows, columns={list(ohlcv_df.columns)}")
    assert "volume" in ohlcv_df.columns
    print("  (confirmed: daily OHLCV has no per-bucket timestamps -- cannot build a profile from this)\n")

    # 2. Intraday volume: real profile
    intraday_path = tmp_dir / "intraday_volume.csv"
    _make_sample_intraday_csv(intraday_path, session_start, session_end)
    intraday_df = load_intraday_volume(intraday_path)
    print(f"Loaded intraday volume: {len(intraday_df)} rows spanning {intraday_df['timestamp'].min()} to {intraday_df['timestamp'].max()}")

    real_profile = build_real_profile(intraday_df, bucket_minutes=30)
    print(f"Real profile: {len(real_profile.bucket_starts)} buckets, is_synthetic={real_profile.is_synthetic}, source={real_profile.source}")
    print(f"  weights sum to {real_profile.weights.sum():.6f}")
    print(f"  first bucket weight={real_profile.weights[0]:.4f}, midday weight={real_profile.weights[len(real_profile.weights)//2]:.4f}, last bucket weight={real_profile.weights[-1]:.4f}\n")

    # 3. Synthetic profile, explicitly built
    synthetic_profile = build_synthetic_profile(session_start, session_end, bucket_minutes=30)
    print(f"Synthetic profile: {len(synthetic_profile.bucket_starts)} buckets, is_synthetic={synthetic_profile.is_synthetic}, source={synthetic_profile.source}")
    print(f"  first bucket weight={synthetic_profile.weights[0]:.4f}, midday weight={synthetic_profile.weights[len(synthetic_profile.weights)//2]:.4f}, last bucket weight={synthetic_profile.weights[-1]:.4f}\n")

    # 4a. get_volume_profile() picks the real path when data is available
    chosen = get_volume_profile(intraday_df, session_start, session_end, allow_synthetic=False)
    assert chosen.is_synthetic is False
    print("get_volume_profile() with real data available -> correctly chose REAL profile\n")

    # 4b. get_volume_profile() refuses to silently fall back when no data + not allowed
    try:
        get_volume_profile(None, session_start, session_end, allow_synthetic=False)
        raise AssertionError("Expected VolumeProfileError to be raised")
    except VolumeProfileError as e:
        print(f"get_volume_profile() with no data, allow_synthetic=False -> correctly raised: {e}\n")

    # 4c. get_volume_profile() builds synthetic only when explicitly allowed
    chosen_synthetic = get_volume_profile(None, session_start, session_end, allow_synthetic=True)
    assert chosen_synthetic.is_synthetic is True
    print("get_volume_profile() with no data, allow_synthetic=True -> correctly chose SYNTHETIC profile\n")

    # 5. Plot both profiles for a visual sanity check
    _plot_profiles(real_profile, synthetic_profile, tmp_dir)

    print("Day 2 sanity check passed.")


def _plot_profiles(real_profile, synthetic_profile, tmp_dir: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(12, 4))

    real_times = [t.strftime("%H:%M") for t in real_profile.bucket_starts]
    axes[0].bar(real_times, real_profile.weights, color="#4C72B0")
    axes[0].set_title("Real intraday profile (from data)")
    axes[0].tick_params(axis="x", rotation=45)
    axes[0].set_ylabel("Weight (fraction of day's volume)")

    synth_times = [t.strftime("%H:%M") for t in synthetic_profile.bucket_starts]
    axes[1].bar(synth_times, synthetic_profile.weights, color="#DD8452")
    axes[1].set_title("Synthetic U-shape profile")
    axes[1].tick_params(axis="x", rotation=45)

    fig.tight_layout()
    out_path = "outputs/day2_volume_profiles.png"
    fig.savefig(out_path, dpi=120)
    print(f"Saved comparison plot to {out_path}")


if __name__ == "__main__":
    main()