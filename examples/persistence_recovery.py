"""Example script demonstrating state snapshots, atomic persistence, and recovery."""

from pathlib import Path
from tempfile import TemporaryDirectory

from engine import (
    EventLog,
    Order,
    OrderType,
    RecordingMatchingEngine,
    Side,
    load_snapshot,
    recover_recording_engine,
    recover_state,
    save_snapshot,
)


def main() -> None:
    print("=== Snapshot Persistence & Fast Recovery Demo ===\n")

    with TemporaryDirectory() as tmp_dir:
        base_dir = Path(tmp_dir)
        log_path = base_dir / "events.jsonl"
        snapshot_path = base_dir / "snapshot.json"

        # 1. Start a recording engine and process initial orders.
        recorder = RecordingMatchingEngine(event_log=EventLog(log_path))
        recorder.submit_order(Order("B1", Side.BUY, OrderType.LIMIT, 10, 100))
        recorder.submit_order(Order("B2", Side.BUY, OrderType.LIMIT, 5, 100))
        recorder.submit_order(Order("S1", Side.SELL, OrderType.LIMIT, 8, 105))
        recorder.submit_order(Order("M1", Side.BUY, OrderType.MARKET, 3))

        # 2. Persist a full engine state snapshot atomically at sequence 4.
        snapshot = recorder.create_snapshot()
        save_snapshot(snapshot, snapshot_path)
        print(
            f"Saved snapshot at sequence={snapshot.last_sequence}, "
            f"next_trade_id={snapshot.next_trade_id}"
        )

        # 3. Continue processing orders after the snapshot checkpoint.
        recorder.submit_order(Order("B3", Side.BUY, OrderType.LIMIT, 12, 99))
        recorder.cancel_order("B1")
        later_trades = recorder.submit_order(
            Order("S2", Side.SELL, OrderType.LIMIT, 4, 100)
        )
        print(
            f"Processed 3 additional commands; generated {len(later_trades)} trade(s)"
        )

        # 4. Recover into a fresh engine using the snapshot + newer delta events only.
        loaded = load_snapshot(snapshot_path)
        result = recover_state(snapshot=loaded, events=log_path)
        recovered = result.matching_engine

        print(
            f"\nRecovered engine (replayed {result.events_replayed} event(s), "
            f"last_sequence={result.last_sequence}):"
        )
        print(f"  Bids:           {recovered.bids()}")
        print(f"  Asks:           {recovered.asks()}")
        print(
            f"  Snapshot match: {recovered.get_snapshot() == recorder.get_snapshot()}"
        )
        print(f"  Trade ID match: {recovered.next_trade_id == recorder.next_trade_id}")
        print(f"  Book valid:     {recovered.order_book.validate_invariants()}")

        # 5. Resume recording new commands seamlessly on the recovered engine.
        resumed = recover_recording_engine(snapshot=snapshot_path, event_log=log_path)
        resumed.submit_order(Order("B4", Side.BUY, OrderType.LIMIT, 6, 98))
        last_event = resumed.event_log.events[-1]
        print(
            f"\nResumed recording engine appended seq={last_event.sequence} "
            f"({last_event.kind} order_id={last_event.order_id})"
        )


if __name__ == "__main__":
    main()
