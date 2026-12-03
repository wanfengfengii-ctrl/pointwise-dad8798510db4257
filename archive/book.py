from dataclasses import dataclass
import json

from archive.reconcile import ReconciledRun


@dataclass(frozen=True)
class FrozenBook:
    book_id: str
    close_id: str
    run_id: str
    edition: dict
    cues: tuple[dict, ...]
    receipts: tuple[dict, ...]

    def as_dict(self):
        return {
            'book_id': self.book_id, 'close_id': self.close_id, 'run_id': self.run_id,
            'edition': self.edition, 'cues': list(self.cues), 'receipts': list(self.receipts),
        }


def build_book(book_id: str, close_id: str, evidence: ReconciledRun) -> FrozenBook:
    return FrozenBook(
        book_id, close_id, evidence.run.run_id, evidence.edition.as_dict(),
        tuple(cue.as_dict() for cue in evidence.cues),
        tuple(receipt.as_dict() for receipt in evidence.receipts),
    )


def encode_book(book: FrozenBook) -> str:
    return json.dumps(book.as_dict(), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def decode_book(payload: str) -> FrozenBook:
    data = json.loads(payload)
    return FrozenBook(
        data['book_id'], data['close_id'], data['run_id'], data['edition'],
        tuple(data['cues']), tuple(data['receipts']),
    )
