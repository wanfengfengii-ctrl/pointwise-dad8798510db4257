from dataclasses import dataclass
from fractions import Fraction
import sqlite3

from player.tempo import BoundaryTempoObservation
from scores.durations import encode_rational, parse_beat_length, parse_rational
from sessions.tempo_orders import TempoOrder, read_tempo_order


@dataclass(frozen=True)
class TempoReceipt:
    order_id: str
    run_id: str
    beat_length: Fraction
    at: Fraction
    beat: int
    phase: Fraction
    application_seq: int

    def as_dict(self):
        return {
            'order_id': self.order_id, 'run_id': self.run_id,
            'beat_length': encode_rational(self.beat_length), 'at': encode_rational(self.at),
            'beat': self.beat, 'phase': encode_rational(self.phase),
            'application_seq': self.application_seq,
        }


def _receipt(row: sqlite3.Row) -> TempoReceipt:
    return TempoReceipt(
        row['order_id'], row['run_id'], parse_beat_length(row['beat_length']),
        parse_rational(row['at']), row['beat'], parse_rational(row['phase']), row['application_seq'],
    )


def record_receipt(db: sqlite3.Connection, order: TempoOrder,
                   observation: BoundaryTempoObservation) -> TempoReceipt:
    if (observation.order_id, observation.run_id, observation.beat_length) != (
        order.order_id, order.run_id, order.beat_length,
    ):
        raise RuntimeError('device observation does not match the registered order')
    receipt = TempoReceipt(
        order.order_id, order.run_id, order.beat_length, observation.at, observation.beat,
        Fraction(0), observation.application_seq,
    )
    prior = get_order_status(db, order.order_id)
    if prior is not None:
        if receipt != prior:
            raise RuntimeError('conflicting facts for a confirmed tempo order')
        return prior
    data = receipt.as_dict()
    db.execute(
        '''INSERT INTO tempo_receipts (order_id, run_id, beat_length, at, beat, phase, application_seq)
           VALUES (:order_id, :run_id, :beat_length, :at, :beat, :phase, :application_seq)''', data,
    )
    return receipt


def get_order_status(db: sqlite3.Connection, order_id: str) -> TempoReceipt | None:
    read_tempo_order(db, order_id)
    row = db.execute('SELECT * FROM tempo_receipts WHERE order_id = ?', (order_id,)).fetchone()
    return _receipt(row) if row is not None else None


def list_receipts(db: sqlite3.Connection, run_id: str) -> list[TempoReceipt]:
    return [_receipt(row) for row in db.execute(
        'SELECT * FROM tempo_receipts WHERE run_id = ? ORDER BY application_seq', (run_id,),
    )]
