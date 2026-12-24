"""Example script demonstrating event recording and deterministic replay."""

from pathlib import Path
from tempfile import TemporaryDirectory

from engine import (
    EventLog,
    Order,
    OrderType,
    RecordingMatchingEngine,
    Side,
    read_events,
    replay_event_log,
)


def main() -> None:
    print("=== Event Recording & Deterministic Replay Demo ===\n")

    with TemporaryDirectory() as tmp_dir:
        log_path = Path(tmp_dir) / "events.jsonl"
        event_log = EventLog(log_path)
        recorder = RecordingMatchingEngine(event_log=event_log)

        print("Submitting orders and cancelling through RecordingMatchingEngine...")
        recorder.submit_order(Order("B1", Side.BUY, OrderType.LIMIT, 10, 100))
        recorder.submit_order(Order("S1", Side.SELL, OrderType.LIMIT, 8, 105))
        recorder.submit_order(Order("S2", Side.SELL, OrderType.LIMIT, 12, 106))
        trades = recorder.submit_order(Order("M1", Side.BUY, OrderType.MARKET, 10))
        cancelled = recorder.cancel_order("B1")

        print(f"Original trades: {trades}")
        print(f"Cancelled B1: {cancelled}")

        # Rejected commands are not appended to the event log.
        print(f"Cancelled missing ID: {recorder.cancel_order('MISSING')}")

        events = read_events(log_path)
        print(f"\nRecorded {len(events)} accepted event(s) in JSON Lines format:")
        for event in events:
            print(f"  seq={event.sequence} {event.kind} order_id={event.order_id}")

        # Reconstruct the entire matching engine state purely from the log file.
        result = replay_event_log(log_path)
        replayed = result.matching_engine

        print(f"\nReplayed {result.events_replayed} event(s):")
        print(f"  Replayed trades: {result.trades}")
        print(
            f"  Snapshot match:  {replayed.get_snapshot() == recorder.get_snapshot()}"
        )
        print(f"  Trades match:    {result.trades == tuple(trades)}")
        print(f"  Book valid:      {replayed.order_book.validate_invariants()}")


if __name__ == "__main__":
    main()
