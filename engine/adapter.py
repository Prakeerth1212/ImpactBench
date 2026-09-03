from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from core.models import ChildOrder, Fill, Side
from engine.matchengine_loader import load_matchengine_core

class MatchEngineAdapter:
    def __init__(self, matchengine_repo_path: str):
        me = load_matchengine_core(matchengine_repo_path)
        self.Order = me.Order
        self.OrderSide = me.OrderSide
        self.OrderType = me.OrderType
        self.Trade = me.Trade
        self.OrderGenerator = me.OrderGenerator
        self.engine = me.MatchingEngine()
        self._qty_carry: Dict[str, float] = {}
        self.trade_log: List[Tuple[datetime, Any]] = []
        self.own_order_ids: set = set()

    def submit_child_order(self,child: ChildOrder,order_type: str = "market",limit_price: Optional[float] = None,) -> List[Fill]:
        int_qty = self._apply_carry(child.parent_order_id, child.quantity)
        if int_qty <= 0:
            return []

        me_side = self.OrderSide.BUY if child.side == Side.BUY else self.OrderSide.SELL

        if order_type == "market":
            me_order = self.Order(
                side=me_side,
                order_type=self.OrderType.MARKET,
                quantity=int_qty,
                symbol=child.symbol,
            )
        elif order_type == "limit":
            if limit_price is None:
                raise ValueError("limit_price is required when order_type='limit'")
            me_order = self.Order(
                side=me_side,
                order_type=self.OrderType.LIMIT,
                quantity=int_qty,
                price=limit_price,
                symbol=child.symbol,
            )
        else:
            raise ValueError(f"Unknown order_type {order_type!r}, expected 'market' or 'limit'")

        self.own_order_ids.add(me_order.order_id)

        trades = self.engine.submit_order(me_order)
        self._record_trades(trades, child.scheduled_time)

        return [
            Fill(
                parent_order_id=child.parent_order_id,
                child_order_id=child.child_order_id,
                price=trade.price,
                quantity=trade.quantity,
                timestamp=child.scheduled_time,
            )
            for trade in trades
        ]

    def submit_raw_order(self, me_order, timestamp: Optional[datetime] = None) -> list:
        trades = self.engine.submit_order(me_order)
        if timestamp is not None:
            self._record_trades(trades, timestamp)
        return trades

    def get_trade_log(self,symbol: Optional[str] = None,start_time: Optional[datetime] = None,end_time: Optional[datetime] = None) -> List[Tuple[datetime, Any]]:
        result = self.trade_log
        if symbol is not None:
            result = [(t, tr) for t, tr in result if tr.symbol == symbol]
        if start_time is not None:
            result = [(t, tr) for t, tr in result if t >= start_time]
        if end_time is not None:
            result = [(t, tr) for t, tr in result if t < end_time]
        return result

    def _record_trades(self, trades, timestamp: datetime) -> None:
        for t in trades:
            self.trade_log.append((timestamp, t))

    def get_market_trade_volume(self,symbol: str,start_time: datetime,end_time: datetime,exclude_own: bool = True) -> float:
        trades = self.get_trade_log(symbol=symbol, start_time=start_time, end_time=end_time)
        if exclude_own:
            trades = [
                (t, tr) for t, tr in trades
                if tr.aggressor_order_id not in self.own_order_ids
                and tr.resting_order_id not in self.own_order_ids
            ]
        return sum(tr.quantity for _, tr in trades)

    def get_book_snapshot(self, symbol: str):
        book = self.engine.get_book(symbol)
        return book.bid_levels(), book.ask_levels()

    def _apply_carry(self, parent_order_id: str, quantity: float) -> int:
        carry = self._qty_carry.get(parent_order_id, 0.0)
        raw = quantity + carry
        int_qty = int(round(raw))
        self._qty_carry[parent_order_id] = raw - int_qty
        return int_qty