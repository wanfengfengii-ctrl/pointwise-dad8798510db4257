from dataclasses import dataclass
from fractions import Fraction
import sqlite3

from scores.durations import encode_rational, parse_beat_length
from sessions.database import Conflict
from sessions.lifecycle import read_run


@dataclass(frozen=True)
class TempoOrder:
    order_id: str
    run_id: str
    beat_length: Fraction


def _order(row: sqlite3.Row) -> TempoOrder:
    return TempoOrder(row['order_id'], row['run_id'], parse_beat_length(row['beat_length']))


def register_tempo_order(db: sqlite3.Connection, run_id: str, order_id: str,
                         beat_length: object) -> TempoOrder:
    order = TempoOrder(order_id, run_id, parse_beat_length(beat_length))
    previous = db.execute('SELECT * FROM tempo_orders WHERE order_id = ?', (order_id,)).fetchone()
    if previous is not None:
        if _order(previous) != order:
            raise Conflict('order_id already binds another run or beat length')
        return order
    if read_run(db, run_id).state == 'closed':
        raise Conflict('rehearsal is closed')
    if db.execute(
        'SELECT 1 FROM shared_cue_sides WHERE run_id = ? LIMIT 1', (run_id,),
    ).fetchone() is not None:
        raise Conflict('shared-cue rehearsals reject tempo changes')
    db.execute('INSERT INTO tempo_orders VALUES (?, ?, ?)', (
        order.order_id, order.run_id, encode_rational(order.beat_length),
    ))
    return order


def read_tempo_order(db: sqlite3.Connection, order_id: str) -> TempoOrder:
    row = db.execute('SELECT * FROM tempo_orders WHERE order_id = ?', (order_id,)).fetchone()
    if row is None:
        raise KeyError('unknown order_id')
    return _order(row)


def list_tempo_orders(db: sqlite3.Connection, run_id: str) -> list[TempoOrder]:
    return [_order(row) for row in db.execute(
        'SELECT * FROM tempo_orders WHERE run_id = ? ORDER BY rowid', (run_id,),
    )]
