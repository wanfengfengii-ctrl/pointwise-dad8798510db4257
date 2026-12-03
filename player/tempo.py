from dataclasses import dataclass, replace
from fractions import Fraction
import sqlite3

from cues.source import changed_source
from player.clock import LocalClock
from player.state import load_device_state, save_device_state
from player.transport import advance_device
from scores.durations import encode_rational, parse_beat_length, parse_rational
from sessions.database import Conflict


@dataclass(frozen=True)
class BoundaryTempoObservation:
    order_id: str
    run_id: str
    beat_length: Fraction
    at: Fraction
    beat: int
    application_seq: int


def observe_boundary_tempo(db: sqlite3.Connection, order_id: str) -> BoundaryTempoObservation | None:
    row = db.execute(
        '''SELECT b.*, c.at, c.beat FROM boundary_observations AS b
           JOIN cues AS c ON c.run_id = b.run_id AND c.seq = b.cue_seq
           WHERE b.order_id = ?''', (order_id,),
    ).fetchone()
    if row is None:
        return None
    return BoundaryTempoObservation(
        row['order_id'], row['run_id'], parse_beat_length(row['beat_length']),
        parse_rational(row['at']), row['beat'], row['application_seq'],
    )


def apply_boundary_tempo(db: sqlite3.Connection, run_id: str, order_id: str,
                         beat_length: Fraction, clock: LocalClock | None = None
                         ) -> BoundaryTempoObservation | None:
    previous = observe_boundary_tempo(db, order_id)
    if previous is not None:
        if (previous.run_id, previous.beat_length) != (run_id, beat_length):
            raise Conflict('device already applied another request under order_id')
        return previous
    state = load_device_state(db, run_id)
    accepted_at = clock(run_id) if clock is not None else None
    # A delayed clock sample can trail a local operation that has already committed.
    at = max(state.at, accepted_at) if accepted_at is not None else state.at
    state, _ = advance_device(db, state, at)
    if state.paused or state.phase.progress != 0:
        return None
    cue = db.execute('SELECT seq, at FROM cues WHERE run_id = ? AND beat = ?', (
        run_id, state.phase.beat,
    )).fetchone()
    if cue is None or parse_rational(cue['at']) != state.at:
        return None
    db.execute(
        '''INSERT INTO boundary_observations (order_id, run_id, beat_length, cue_seq)
           VALUES (?, ?, ?, ?)''',
        (order_id, run_id, encode_rational(beat_length), cue['seq']),
    )
    save_device_state(db, replace(state, source=changed_source(order_id, beat_length)))
    return observe_boundary_tempo(db, order_id)
