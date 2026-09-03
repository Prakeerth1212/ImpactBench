from __future__ import annotations
import importlib
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_MATCHENGINE_MODULE_NAMES = (
    "core", "core.order", "core.order_book", "core.trade", "core.matching_engine",
    "simulator", "simulator.order_generator",
)

@dataclass
class MatchEngineClasses:
    MatchingEngine: Any
    Order: Any
    OrderSide: Any
    OrderType: Any
    Trade: Any
    OrderGenerator: Any

def load_matchengine_core(matchengine_repo_path: str | Path) -> MatchEngineClasses:
    """
    matchengine_repo_path: filesystem path to your LOCAL CLONE of
    github.com/Prakeerth1212/MatchEngine (the folder that directly contains
    its core/, api/, simulator/ subfolders).
    """
    repo_path = Path(matchengine_repo_path).resolve()
    if not (repo_path / "core" / "matching_engine.py").is_file():
        raise FileNotFoundError(
            f"{repo_path} doesn't look like a MatchEngine checkout -- "
            f"expected to find core/matching_engine.py under it."
        )
    saved_modules = {name: sys.modules.get(name) for name in _MATCHENGINE_MODULE_NAMES}
    saved_path = list(sys.path)

    for name in _MATCHENGINE_MODULE_NAMES:
        sys.modules.pop(name, None)
    our_project_root = Path(__file__).resolve().parent.parent

    def _resolves_to_our_root(entry: str) -> bool:
        if entry == "":
            return True  
        try:
            return Path(entry).resolve() == our_project_root
        except OSError:
            return False

    filtered_path = [p for p in sys.path if not _resolves_to_our_root(p)]
    sys.path[:] = [str(repo_path)] + filtered_path

    try:
        me_order = importlib.import_module("core.order")
        me_trade = importlib.import_module("core.trade")
        me_matching_engine = importlib.import_module("core.matching_engine")
        me_order_generator = importlib.import_module("simulator.order_generator")

        classes = MatchEngineClasses(
            MatchingEngine=me_matching_engine.MatchingEngine,
            Order=me_order.Order,
            OrderSide=me_order.OrderSide,
            OrderType=me_order.OrderType,
            Trade=me_trade.Trade,
            OrderGenerator=me_order_generator.OrderGenerator,
        )
    finally:
        for name in _MATCHENGINE_MODULE_NAMES:
            sys.modules.pop(name, None)
        for name, module in saved_modules.items():
            if module is not None:
                sys.modules[name] = module
        sys.path[:] = saved_path

    return classes