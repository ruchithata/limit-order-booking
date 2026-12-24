# Public API Reference

All public classes, type aliases, exceptions, and helper functions are exported from the top-level `engine` package. Prefer importing directly from `engine` rather than internal modules.

```python
from engine import (
    MatchingEngine,
    Order,
    OrderBook,
    OrderBookSnapshot,
    OrderType,
    Side,
    Trade,
)
```

Package version: `engine.__version__` (`"0.1.0"`).

---

## 1. Domain Types & Core Models

### `OrderId`
Type alias: `int | str`.

- Integer IDs must be unsigned 64-bit integers (`0 <= order_id <= 2**64 - 1`). Booleans are rejected.
- String IDs must be non-empty and not whitespace-only.

### `Side`
String enum (`str, Enum`) representing order direction:
- `Side.BUY` (`"BUY"`)
- `Side.SELL` (`"SELL"`)

### `OrderType`
String enum (`str, Enum`) representing order instruction type:
- `OrderType.LIMIT` (`"LIMIT"`) — rests on the book if unfilled; requires a positive integer `price`.
- `OrderType.MARKET` (`"MARKET"`) — executes immediately against resting liquidity; cancels any unfilled remainder; requires `price=None`.

### `Order`
Validated mutable dataclass (`slots=True`) representing an order submitted to the engine.

| Field | Type | Notes |
| :--- | :--- | :--- |
| `order_id` | `OrderId` | Unique among currently active orders in a book. |
| `side` | `Side` | `Side.BUY` or `Side.SELL`. |
| `order_type` | `OrderType` | `OrderType.LIMIT` or `OrderType.MARKET`. |
| `quantity` | `int` | Original size (`1 <= quantity <= 2**64 - 1`). |
| `price` | `int \| None` | Tick price (`1 <= price <= 2**64 - 1`) for `LIMIT`; `None` for `MARKET`. |
| `remaining_quantity` | `int` | Initialized to `quantity`; reduced on each fill. |
| `is_cancelled` | `bool` | Initialized to `False`; set to `True` when cancelled. |

Key properties and methods:
- `is_filled -> bool`: Returns `True` when `remaining_quantity == 0`.
- `apply_fill(quantity: int) -> None`: Decrements `remaining_quantity` after validating bounds.
- `cancel() -> None`: Sets `is_cancelled = True`. For resting orders, always prefer `MatchingEngine.cancel_order()` or `OrderBook.cancel_order()` so the active index and price-level totals remain synchronized.

### `Trade`
Immutable dataclass (`frozen=True, slots=True`) recording a single execution between a resting maker order and an incoming taker order.

| Field | Type | Notes |
| :--- | :--- | :--- |
| `trade_id` | `int` | Strictly increasing positive integer assigned by `MatchingEngine`. |
| `buy_order_id` | `OrderId` | ID of the buying participant. |
| `sell_order_id` | `OrderId` | ID of the selling participant. |
| `price` | `int` | Execution tick price (always the resting maker's price). |
| `quantity` | `int` | Quantity executed in this fill. |
| `maker_order_id` | `OrderId` | ID of the resting order on the book. |
| `taker_order_id` | `OrderId` | ID of the incoming order that triggered the match. |

Validation enforces `buy_order_id != sell_order_id` and `{maker_order_id, taker_order_id} == {buy_order_id, sell_order_id}`.

---

## 2. Matching Engine

### `MatchingEngine(order_book: OrderBook | None = None)`
Continuous double-auction matching core implementing strict **price-time priority (FIFO)**.

#### Matching Semantics
1. Incoming orders match against the opposite side's best price first (lowest ask for `BUY`, highest bid for `SELL`).
2. Within the same price level, resting orders execute strictly in FIFO arrival order.
3. Trades always execute at the **resting maker's price**.
4. Partial fills leave the remaining quantity resting at the front of the maker's price level (preserving time priority).
5. If an incoming `LIMIT` order still has `remaining_quantity > 0`, the remainder rests in the order book.
6. If an incoming `MARKET` order still has `remaining_quantity > 0`, the unfilled remainder is cancelled (`order.is_cancelled = True`) and never enters the book.
7. Submitting a non-`Order`, an already cancelled/filled order, or an `order_id` matching an active resting order raises `TypeError` or `ValueError`.
8. Cancelled or fully filled order IDs are removed from the active index and may be reused for subsequent orders.

#### Properties & Methods
| Member | Returns | Description |
| :--- | :--- | :--- |
| `__len__()` | `int` | Number of active resting orders in the underlying book. |
| `order_book` | `OrderBook` | Underlying order book instance. |
| `next_trade_id` | `int` | Next trade ID to be assigned to an execution. |
| `submit_order(order)` | `list[Trade]` | Matches `order` against resting liquidity and rests/cancels any remainder. |
| `cancel_order(order_id)` | `bool` | Cancels an active resting order in amortized $O(1)$ time; returns `False` if unknown or inactive. |
| `get_order(order_id)` | `Order \| None` | Looks up an active resting order by ID. |
| `best_bid_price()` | `int \| None` | Highest active bid price, or `None` if no bids exist. |
| `best_ask_price()` | `int \| None` | Lowest active ask price, or `None` if no asks exist. |
| `get_snapshot(depth=None)` | `OrderBookSnapshot` | Immutable market-depth snapshot (alias: `snapshot(depth=None)`). |
| `bids(depth=None)` | `tuple[LevelSnapshot, ...]` | Active bid levels sorted descending (alias: `get_bids(depth=None)`). |
| `asks(depth=None)` | `tuple[LevelSnapshot, ...]` | Active ask levels sorted ascending (alias: `get_asks(depth=None)`). |
| `create_snapshot(last_sequence=0)` | `EngineSnapshot` | Creates a full state snapshot suitable for persistence/recovery. |
| `save_snapshot(path, last_sequence=0)` | `Path` | Creates and atomically saves a full state snapshot to disk. |

---

## 3. Order Book & Market-Depth Snapshots

### `OrderBook`
In-memory order book storing bid/ask price levels, lazy min-heaps, FIFO queues, and the active order index.

Common inspection methods: `best_bid_price()`, `best_ask_price()`, `get_order(order_id)`, `get_snapshot(depth=None)`, `snapshot(depth=None)`, `bids(depth=None)`, `asks(depth=None)`, `get_bids(depth=None)`, `get_asks(depth=None)`.

Diagnostic method:
- `validate_invariants() -> bool`: Checks consistency across price levels, heaps, FIFO queues, aggregate quantities, and the active order index. Raises `AssertionError` on corruption; returns `True` when valid. Intended for tests, recovery verification, and debugging rather than the hot matching path.

### `LevelSnapshot` (alias: `PriceLevelSnapshot`)
Immutable tuple subclass representing aggregated liquidity at a single price tick: `(price, quantity)`.

- Supports tuple unpacking (`price, qty = level`), indexing (`level[0]`, `level["price"]`), and properties (`.price`, `.quantity`).
- Both `price` and `quantity` must be positive integers (booleans rejected).

### `OrderBookSnapshot`
Immutable point-in-time view of aggregated market depth (`bids` descending by price, `asks` ascending by price).

- Properties: `bids: tuple[LevelSnapshot, ...]`, `asks: tuple[LevelSnapshot, ...]`.
- Validates strict ordering on direct construction (`ValueError` if bids are not strictly descending or asks are not strictly ascending).
- Depth parameter rules for `get_snapshot(depth=...)`:
  - `None`: returns all active price levels.
  - `0`: returns empty tuples for both sides.
  - Negative integer: raises `ValueError`.
  - Non-integer or `bool`: raises `TypeError`.
- Existing snapshots are completely unaffected by subsequent orders, trades, or cancellations.

---

## 4. Event Logging, Recording & Deterministic Replay

> **Note on durability**: `EventLog` flushes writes after each append, but does not `fsync` or couple log writes transactionally with in-memory engine state. It is designed as a deterministic replay journal rather than a crash-safe production WAL.

### `EngineEvent`
Immutable, validated dataclass representing an accepted command:
- `kind`: `"ORDER_SUBMITTED"` or `"ORDER_CANCELLED"`.
- `sequence`: Contiguous positive integer (`1, 2, 3, ...`).
- `order_id`: `OrderId`.
- `side`, `order_type`, `quantity`, `price`: Required for `"ORDER_SUBMITTED"` (`price=None` for `MARKET`); must all be `None` for `"ORDER_CANCELLED"`.
- Methods: `to_dict() -> dict[str, object]`, `from_dict(data: object) -> EngineEvent`.

### `EventLog(path: str | Path | None = None)`
Append-only in-memory event sequence optionally mirrored to a JSON Lines (`.jsonl`) file. Opening an existing file loads and validates prior records so sequence numbering continues seamlessly.

- `events -> tuple[EngineEvent, ...]`: Immutable copy of recorded events.
- `append_submission(*, order_id, side, order_type, quantity, price) -> EngineEvent`
- `append_cancellation(order_id) -> EngineEvent`

### `read_events(path: str | Path) -> tuple[EngineEvent, ...]`
Reads and validates a JSON Lines event log file, rejecting blank lines, invalid JSON/fields, and sequence gaps with `ValueError`.

### `RecordingMatchingEngine(matching_engine=None, event_log=None)`
Facade wrapping a `MatchingEngine` and an `EventLog`. Only **accepted** submissions and cancellations that returned `True` are recorded.

Key methods: `submit_order(order)`, `cancel_order(order_id)`, `get_snapshot(depth=None)`, `get_order(order_id)`, `best_bid_price()`, `best_ask_price()`, `create_snapshot()`, `save_snapshot(path)`, `__len__()`.

Properties: `matching_engine`, `event_log`, `next_trade_id`, `order_book`.

### `ReplayError` & `ReplayResult`
- `ReplayError(RuntimeError)`: Raised when a recorded event cannot be replayed (e.g., sequence gap, invalid order, or cancelling an inactive order).
- `ReplayResult`: Frozen dataclass with `matching_engine: MatchingEngine`, `trades: tuple[Trade, ...]`, and `events_replayed: int`.

### `replay_events(events)` & `replay_event_log(source)`
Reconstruct a fresh `MatchingEngine` from an iterable of `EngineEvent` instances (`replay_events`) or from an `EventLog` / JSONL file path (`replay_event_log`), returning a `ReplayResult`.

---

## 5. Full State Snapshots, Persistence & Recovery

Unlike L2 market-depth snapshots (`OrderBookSnapshot`), persistence snapshots (`EngineSnapshot`) capture every individual resting limit order with its `order_id`, `quantity`, `remaining_quantity`, and exact FIFO position so the matching engine can be restored identically.

### `OrderSnapshot`
Immutable serializable record of a single active resting `LIMIT` order.

- Fields: `order_id`, `side`, `order_type`, `quantity`, `price`, `remaining_quantity` (defaults to `quantity` when sentinel `-1` is passed).
- Helpers: `from_order(order)`, `to_order()`, `to_dict()`, `from_dict(data)`.

### `EngineSnapshot` (alias: `Snapshot`)
Immutable full engine state checkpoint:
- `bids: tuple[OrderSnapshot, ...]` — descending by price, FIFO within each level.
- `asks: tuple[OrderSnapshot, ...]` — ascending by price, FIFO within each level.
- `next_trade_id: int` — preserves trade ID continuity after restoration.
- `last_sequence: int` — event log sequence number already reflected in this snapshot.

Validation rejects duplicate order IDs, wrong sides, unordered price levels, and crossed books (`best_bid >= best_ask`).

Methods & helpers:
- `EngineSnapshot.from_engine(engine, last_sequence=None)` / `create_snapshot(engine, last_sequence=None)`
- `snapshot.restore_engine()` / `restore_engine_from_snapshot(snapshot)` (validates invariants)
- `snapshot.restore_book()` / `restore_book_from_snapshot(snapshot)`
- `snapshot.to_dict()`, `snapshot.to_json()`, `EngineSnapshot.from_dict(data)`, `EngineSnapshot.from_json(text)`

### Atomic Persistence (`save_snapshot`, `load_snapshot`, `SnapshotManager`)
- `save_snapshot(snapshot: EngineSnapshot, path: str | Path) -> Path`: Writes JSON to a temporary sibling file, calls `flush()` + `os.fsync()`, and atomically replaces the target path via `os.replace()`. Cleans up the temp file on failure.
- `load_snapshot(path: str | Path) -> EngineSnapshot`: Reads, parses, and validates a snapshot JSON file. Raises `FileNotFoundError` if missing.
- `SnapshotManager(directory: str | Path)`:
  - `save(snapshot, filename=None) -> Path` (defaults to `snapshot_{last_sequence:08d}.json`).
  - `load(filename) -> EngineSnapshot`.
  - `list_snapshots() -> list[Path]`.
  - `latest() -> EngineSnapshot | None`.

### Recovery (`recover_state`, `recover_engine`, `recover_recording_engine`)
- `RecoveryError(ReplayError)`: Raised on sequence gaps, invalid event kinds, failed cancellations, or replay failures during recovery.
- `RecoveryResult`: Frozen dataclass with `matching_engine`, `snapshot`, `trades`, `events_replayed`, and `last_sequence`.
- `recover_state(snapshot=None, events=None) -> RecoveryResult`:
  1. Restores the engine from `snapshot` (an `EngineSnapshot`, file path, or `None`).
  2. Skips events with `sequence <= last_sequence`.
  3. Replays remaining events strictly in sequence order, raising `RecoveryError` on gaps or invalid commands.
  4. Validates book invariants via `order_book.validate_invariants()` before returning.
- `recover_engine(snapshot=None, events=None) -> MatchingEngine`: Convenience wrapper returning only the reconstructed `MatchingEngine`.
- `recover_recording_engine(snapshot=None, event_log=None) -> RecordingMatchingEngine`: Recovers engine state and returns a `RecordingMatchingEngine` wired to continue appending to `event_log`.
