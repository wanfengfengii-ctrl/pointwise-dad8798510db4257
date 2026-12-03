from dataclasses import dataclass
import sqlite3

from archive.book import FrozenBook, build_book
from archive.reconcile import reconcile_run
from archive.storage import read_frozen_book, record_pending_close, store_frozen_book
from cues.readback import read_heard
from player.state import close_device_state
from scores.editions import read_edition
from sessions.lifecycle import finish_run, mark_waiting_to_close, read_run
from sessions.order_results import list_receipts
from sessions.shared_cues import build_shared_cue_entry, shared_close_pending
from sessions.tempo_orders import list_tempo_orders


@dataclass(frozen=True)
class ClosingResult:
    run_id: str
    state: str
    book: FrozenBook | None

    def as_dict(self):
        return {
            'run_id': self.run_id, 'state': self.state,
            'book_id': self.book.book_id if self.book else None,
            'book': self.book.as_dict() if self.book else None,
        }


def close_run(db: sqlite3.Connection, run_id: str, close_id: str) -> ClosingResult:
    run = read_run(db, run_id)
    record_pending_close(db, close_id, run_id)
    book_id = f'book-{run_id}'
    previous = read_frozen_book(db, book_id)
    if previous is not None:
        return ClosingResult(run_id, 'closed', previous)
    if shared_close_pending(db, run_id):
        # Both sides of the shared sheet must have a settled designated beat.
        mark_waiting_to_close(db, run_id)
        return ClosingResult(run_id, 'waiting', None)
    orders = list_tempo_orders(db, run_id)
    receipts = list_receipts(db, run_id)
    if {order.order_id for order in orders} != {receipt.order_id for receipt in receipts}:
        mark_waiting_to_close(db, run_id)
        return ClosingResult(run_id, 'waiting', None)
    edition = read_edition(db, run.edition_id)
    evidence = reconcile_run(run, edition, read_heard(db, run_id), receipts)
    shared_cue = build_shared_cue_entry(db, run_id)
    book = build_book(book_id, close_id, evidence, shared_cue)
    store_frozen_book(db, book)
    close_device_state(db, run_id)
    finish_run(db, run_id)
    return ClosingResult(run_id, 'closed', book)
