from __future__ import annotations
from pathlib import Path
from typing import Union
import pandas as pd

REQUIRED_OHLCV_COLUMNS = {"date", "open", "high", "low", "close", "volume"}
REQUIRED_INTRADAY_COLUMNS = {"timestamp", "volume"}

class DataLoadError(Exception):
    pass

def load_daily_ohlcv(path: Union[str, Path]) -> pd.DataFrame:
    df = pd.read_csv(path)
    _validate_columns(df, REQUIRED_OHLCV_COLUMNS, path)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)
    return df

def load_intraday_volume(path: Union[str, Path]) -> pd.DataFrame:
    df = pd.read_csv(path)
    _validate_columns(df, REQUIRED_INTRADAY_COLUMNS, path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").reset_index(drop=True)
    if df["timestamp"].dt.date.nunique() > 1:
        raise DataLoadError(f"{path}: intraday volume file spans multiple dates ({df['timestamp'].dt.date.nunique()}); ""expected a single trading day per file.")
    return df

def intraday_data_available(path: Union[str, Path]) -> bool:

    return Path(path).is_file()

def _validate_columns(df: pd.DataFrame, required: set, path: Union[str, Path]) -> None:
    missing = required - set(df.columns.str.lower())
    if missing:
        raise DataLoadError(f"{path}: missing required columns {missing}. Found: {list(df.columns)}")