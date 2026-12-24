# Deterministic In-Memory Limit Order Book & Matching Core

A deterministic, zero-dependency electronic order matching engine written in Python 3.10+. It models a continuous double-auction exchange core with strict **Price-Time Priority (FIFO)**, fixed-point integer tick pricing, amortized $O(1)$ cancellations, immutable market-depth snapshots, deterministic event logging/replay, atomic state persistence, and a reproducible benchmark/stress-testing suite.

---

## Key Features

- **Strict Price-Time Priority (FIFO)**: Matches incoming orders against the best resting price first and oldest arrival time within each price tier, executing at the resting maker's price.
- **Fixed-Point Integer Pricing**: Prices and quantities are validated unsigned 64-bit integers representing ticks (e.g., cents), eliminating IEEE-754 floating-point drift.
- **Amortized $O(1)$ Cancellation**: Hash-indexed tombstone deletion marks cancelled orders in place and evicts them lazily when they reach the front of a queue.
- **Immutable Market-Depth Snapshots**: `OrderBookSnapshot` and `LevelSnapshot` expose read-only aggregated bids/asks without leaking internal heaps, deques, or indexes.
- **Event Logging & Deterministic Replay**: `RecordingMatchingEngine` and `EventLog` record accepted commands in JSON Lines format for exact reconstruction via `replay_event_log`.
- **State Persistence & Fast Recovery**: `EngineSnapshot` serializes active resting orders and trade IDs with atomic disk writes (`save_snapshot`) so restarts only replay events recorded after the latest checkpoint (`recover_state`).
- **Benchmarking, Memory Profiling & Stress Testing**: Reproducible workloads, `tracemalloc` peak memory tracking, large-scale stress tests, and baseline regression comparison.
- **Zero Runtime Dependencies**: Standard library only.

---

## 1. Architectural Overview & Time Complexities

The matching core operates entirely in memory to isolate order-matching logic from network and storage I/O.

```text
                  MATCHING CORE TOPOLOGY

     [ BIDS: Inverted Min-Heap ]                 [ ASKS: Min-Heap ]
        (Highest Price on top)                 (Lowest Price on top)
                 │                                       │
                 ▼                                       ▼
        Price Tier: 10050                       Price Tier: 10060
   deque([Order A] -> [Order B])           deque([Order C] -> [Order D])
            (FIFO Queue)                            (FIFO Queue)
                 ▲                                       ▲
                 └───────────────────┬───────────────────┘
                                     │
                    [ Inverted Order Index: Dict ]
                        order_id ──> (Order, PriceLevel)
                         (O(1) Soft Cancellation)
```

### Algorithmic Complexity Guarantees

| Operation | Implementation Structure | Time Complexity | Engineering Rationale |
| :--- | :--- | :--- | :--- |
| **Top-of-Book Peek** | Binary Heap (`heapq`) | $O(1)$ amortized | Best bid and ask prices sit at the heap root; stale empty levels are popped lazily. |
| **New Limit Resting** | Binary Heap + Hash Map | $O(\log P)$ | $P$ is active price tiers (typically much smaller than total orders $N$). |
| **Trade Execution** | Doubly-ended Queue (`collections.deque`) | $O(1)$ per fill | Appends to tail and consumes/pops directly from head to enforce FIFO. |
| **Order Cancellation** | Inverted Hash Index + Tombstone | $O(1)$ amortized | Marks `is_cancelled = True` in place instead of scanning the FIFO queue. |
| **Market-Depth Snapshot** | Sorted Price Tiers + Tuple | $O(P \log P)$ | Produces immutable aggregated bids/asks without mutating internal structures. |

### Core Design Principles

- **Fixed-Point Tick Arithmetic**: Integer prices and quantities prevent precision rounding errors across long execution histories.
- **Lazy Tombstone Deletion**: `cancel_order()` flags orders in place and deducts their remaining quantity from the price level immediately; dead entries are discarded lazily when inspected at the front.
- **Decoupled Pure State Machine**: The matching core has no networking, framework, or storage coupling—orders go in, immutable `Trade` records come out.

---

## 2. Project Layout

```plaintext
limit-order-booking/
├── benchmarks/
│   ├── __init__.py          # Benchmark package initialization
│   ├── workloads.py         # Deterministic synthetic workload generators
│   ├── regression.py        # Baseline comparison and regression reporting
│   ├── run_benchmarks.py    # Benchmark runner, memory profiler, and CLI
│   └── README.md            # Benchmark methodology and usage guide
├── docs/
│   └── API.md               # Complete public API reference
├── engine/
│   ├── __init__.py          # Public API exports
│   ├── event_log.py         # Validated append-only JSON Lines command log
│   ├── matching_engine.py   # Continuous double-auction matching engine
│   ├── order.py             # Order and Trade domain models
│   ├── order_book.py        # OrderBook and market-depth snapshot types
│   ├── order_index.py       # Active order-ID lookup index
│   ├── persistence.py       # Atomic snapshot save/load and SnapshotManager
│   ├── price_level.py       # Per-price FIFO order queue
│   ├── recording.py         # RecordingMatchingEngine facade
│   ├── recovery.py          # Snapshot restoration + delta event replay
│   ├── replay.py            # Deterministic full-log replay
│   ├── snapshot.py          # Full engine state snapshot serialization
│   └── types.py             # Side and OrderType enums
├── examples/
│   ├── basic_usage.py           # Limit orders, matching, snapshots, cancellation
│   ├── event_replay.py          # Event recording and deterministic replay
│   └── persistence_recovery.py  # Atomic snapshots and fast delta recovery
├── tests/                   # Unit, invariant, replay, recovery, and stress tests
├── .github/workflows/ci.yml # GitHub Actions CI (Python 3.10–3.13)
├── pyproject.toml           # Packaging, pytest, and Ruff configuration
└── README.md
```

---

## 3. Installation & Setup

### Prerequisites
- Python **3.10+** (tested in CI on Python 3.10, 3.11, 3.12, and 3.13).

```bash
# Clone the repository
git clone https://github.com/ruchithata/limit-order-booking.git
cd limit-order-booking

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate  # On Windows PowerShell: .venv\Scripts\Activate.ps1

# Install the package in editable mode with dev tools (pytest + ruff)
pip install -e ".[dev]"
```

The runtime library has **zero third-party dependencies** (`pip install -e .` installs no external packages).

---

## 4. Usage Examples

See [`docs/API.md`](docs/API.md) for the complete reference of every class, method, exception, and helper exported from `engine`.

### Matching, Snapshots, and Cancellation

```python
from engine import MatchingEngine, Order, OrderType, Side

engine = MatchingEngine()

# Submit resting limit orders
engine.submit_order(Order("B1", Side.BUY, OrderType.LIMIT, quantity=10, price=100))
engine.submit_order(Order("S1", Side.SELL, OrderType.LIMIT, quantity=5, price=105))

# Inspect an immutable market-depth snapshot
snapshot = engine.get_snapshot()
print("Bids:", snapshot.bids)  # (LevelSnapshot(price=100, quantity=10),)
print("Asks:", snapshot.asks)  # (LevelSnapshot(price=105, quantity=5),)

# Limit snapshot depth to top N price levels
top1 = engine.get_snapshot(depth=1)

# Execute an incoming market order
trades = engine.submit_order(Order("M1", Side.BUY, OrderType.MARKET, quantity=3))
for trade in trades:
    print(f"Trade #{trade.trade_id}: {trade.quantity} @ {trade.price}")

# Cancel a resting order in amortized O(1) time
engine.cancel_order("B1")
```

### State Persistence, Event Logging & Fast Recovery

```text
                  RECOVERY WORKFLOW TOPOLOGY

     [ Event Journal: events.jsonl ]
      (Events 1 .. 1,000,000)
              │
              ├─── Events 1..500,000 (Already incorporated)
              │
     [ Snapshot: snapshot.json ] ───> Restore Engine State directly
      (Taken at sequence 500,000)
              │
              └─── Events 500,001..1,000,000 ───> Replay ONLY newer delta
                                                         │
                                                         ▼
                                              [ Fully Restored Engine ]
```

```python
from engine import (
    EventLog,
    Order,
    OrderType,
    RecordingMatchingEngine,
    Side,
    recover_recording_engine,
    recover_state,
    save_snapshot,
)

# 1. Process commands with append-only event logging
log = EventLog("events.jsonl")
recorder = RecordingMatchingEngine(event_log=log)
recorder.submit_order(Order("B1", Side.BUY, OrderType.LIMIT, 10, 100))
recorder.submit_order(Order("S1", Side.SELL, OrderType.LIMIT, 5, 105))

# 2. Save a full engine state snapshot atomically
save_snapshot(recorder.create_snapshot(), "snapshot.json")

# 3. Continue processing orders after the checkpoint
recorder.submit_order(Order("B2", Side.BUY, OrderType.LIMIT, 8, 99))
recorder.cancel_order("B1")

# 4. Recover using snapshot + newer events only
result = recover_state(snapshot="snapshot.json", events="events.jsonl")
print(f"Replayed {result.events_replayed} newer event(s)")

# 5. Or resume recording seamlessly with contiguous sequence numbers
active_recorder = recover_recording_engine(
    snapshot="snapshot.json", event_log="events.jsonl"
)
active_recorder.submit_order(Order("B3", Side.BUY, OrderType.LIMIT, 4, 98))
```

> **Note**: `EventLog` flushes writes to disk after each append, but does not `fsync` or couple log appends transactionally with in-memory updates. It is a deterministic replay journal rather than a crash-safe production WAL.

### Runnable Example Scripts

```bash
# Limit orders, market matching, snapshots, and cancellation
python examples/basic_usage.py

# Recording accepted commands to JSON Lines and replaying them
python examples/event_replay.py

# Atomic state snapshots and fast recovery from delta events
python examples/persistence_recovery.py
```

---

## 5. Testing & Code Quality

Run the exact same verification suite configured in [`.github/workflows/ci.yml`](.github/workflows/ci.yml):

```bash
# Run all unit, invariant, replay, recovery, regression, and stress tests
python -m pytest -v

# Run Ruff lint checks
python -m ruff check .

# Verify formatting
python -m ruff format --check .
```

---

## 6. Performance Benchmarks & Stress Testing

The `benchmarks/` package provides deterministic synthetic workloads, `tracemalloc` peak memory profiling, high-volume stress testing, and baseline regression comparison:

```bash
# Standard benchmark suite
python -m benchmarks.run_benchmarks

# Quick smoke run
python -m benchmarks.run_benchmarks --quick

# Large-scale workloads (up to 100,000+ orders)
python -m benchmarks.run_benchmarks --large

# Stress suite (deep books, 80% cancellation churn, high-volume mixed flow)
python -m benchmarks.run_benchmarks --suite stress

# Save and compare against a baseline JSON file
python -m benchmarks.run_benchmarks --save-baseline baseline.json
python -m benchmarks.run_benchmarks --baseline baseline.json
```

See [`benchmarks/README.md`](benchmarks/README.md) for workload descriptions, methodology, memory profiling details, and regression tolerances.

---

## 7. Future Systems Directions

- **Contiguous Memory Pools**: Porting the matching core to C++20 or Rust with intrusive linked lists and pre-allocated pools to reduce allocator overhead.
- **Direct Tick Array Indexing**: Replacing heaps with dense tick arrays and bitboards inside active price bands for constant-time best-price lookup.
- **Crash-Safe WAL**: Moving to `fsync`-backed binary append-only logs or memory-mapped ring buffers for production durability.

---

## License

MIT — see [LICENSE](LICENSE).
