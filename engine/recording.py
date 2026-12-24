"""Recording facade around the existing matching engine."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from engine.event_log import EventLog
from engine.matching_engine import MatchingEngine
from engine.order import Order, OrderId, Trade
from engine.order_book import OrderBook, OrderBookSnapshot

if TYPE_CHECKING:
    from engine.snapshot import EngineSnapshot


class RecordingMatchingEngine:
    """Record successful order submissions and cancellations.

    Events are appended after engine operations succeed. The log and in-memory
    engine are not a transactional pair; see EventLog's durability notes.
    """

    def __init__(
        self,
        matching_engine: MatchingEngine | None = None,
        event_log: EventLog | None = None,
    ) -> None:
        self.matching_engine = (
            matching_engine if matching_engine is not None else MatchingEngine()
        )
        self.event_log = event_log or EventLog()

    def submit_order(self, order: Order) -> list[Trade]:
        """Submit an order and append a submission event if accepted."""
        trades = self.matching_engine.submit_order(order)
        self.event_log.append_submission(
            order_id=order.order_id,
            side=order.side,
            order_type=order.order_type,
            quantity=order.quantity,
            price=order.price,
        )
        return trades

    def cancel_order(self, order_id: OrderId) -> bool:
        """Cancel an active order and append a cancellation event if cancelled."""
        cancelled = self.matching_engine.cancel_order(order_id)
        if cancelled:
            self.event_log.append_cancellation(order_id)
        return cancelled

    def get_snapshot(self, depth: int | None = None) -> OrderBookSnapshot:
        """Return an immutable market-depth snapshot of the order book."""
        return self.matching_engine.get_snapshot(depth)

    def get_order(self, order_id: OrderId) -> Order | None:
        """Look up an active resting order by ID, or return None if not found."""
        return self.matching_engine.get_order(order_id)

    def best_bid_price(self) -> int | None:
        """Return the highest active buy price, or None if no bids exist."""
        return self.matching_engine.best_bid_price()

    def best_ask_price(self) -> int | None:
        """Return the lowest active sell price, or None if no asks exist."""
        return self.matching_engine.best_ask_price()

    @property
    def next_trade_id(self) -> int:
        """Return the next trade ID that will be assigned to an execution."""
        return self.matching_engine.next_trade_id

    @property
    def order_book(self) -> OrderBook:
        """Return the underlying OrderBook instance."""
        return self.matching_engine.order_book

    def create_snapshot(self) -> EngineSnapshot:
        """Create a full state snapshot tagged with the current log sequence."""
        from engine.snapshot import EngineSnapshot

        return EngineSnapshot.from_engine(self)

    def save_snapshot(self, path: str | Path) -> Path:
        """Save a full state snapshot tagged with the current log sequence."""
        from engine.persistence import save_snapshot

        return save_snapshot(self.create_snapshot(), path)

    def __len__(self) -> int:
        """Return the number of active orders in the underlying book."""
        return len(self.matching_engine)
