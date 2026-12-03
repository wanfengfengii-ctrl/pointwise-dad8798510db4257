from dataclasses import dataclass, replace
from fractions import Fraction
import sqlite3

from cues.source import CueSource, initial_source
from player.phase import Phase
from scores.durations import encode_rational, parse_beat_length, parse_rational
from scores.editions import Edition


@dataclass(frozen=True)
class DeviceState:
    run_id: str
    edition_id: str
    at: Fraction
    phase: Phase
    paused: bool
    closed: bool
    source: CueSource

    def as_dict(self):
        return {
            'run_id': self.run_id, 'edition_id': self.edition_id,
            'at': encode_rational(self.at), 'beat': self.phase.beat,
            'phase': encode_rational(self.phase.progress),
            'paused': self.paused, 'closed': self.closed, 'source': self.source.as_dict(),
        }


def create_device_state(db: sqlite3.Connection, run_id: str, edition: Edition) -> DeviceState:
    state = DeviceState(
        run_id, edition.edition_id, Fraction(0), Phase(), False, False,
        initial_source(edition.proof.beat_length),
    )
    db.execute(
        'INSERT INTO devices VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (run_id, '0', 0, '0', 0, 0, encode_rational(state.source.beat_length), None),
    )
    return state


def load_device_state(db: sqlite3.Connection, run_id: str) -> DeviceState:
    row = db.execute(
        '''SELECT devices.*, runs.edition_id FROM devices
           JOIN runs USING (run_id) WHERE devices.run_id = ?''', (run_id,),
    ).fetchone()
    if row is None:
        raise KeyError('unknown run_id')
    return DeviceState(
        run_id, row['edition_id'], parse_rational(row['at']),
        Phase(row['beat'], parse_rational(row['phase'])), bool(row['paused']), bool(row['closed']),
        CueSource(row['source_order'], parse_beat_length(row['beat_length'])),
    )


def save_device_state(db: sqlite3.Connection, state: DeviceState) -> None:
    db.execute(
        '''UPDATE devices SET at = ?, beat = ?, phase = ?, paused = ?, closed = ?,
                  beat_length = ?, source_order = ? WHERE run_id = ?''',
        (encode_rational(state.at), state.phase.beat, encode_rational(state.phase.progress),
         state.paused, state.closed, encode_rational(state.source.beat_length),
         state.source.order_id, state.run_id),
    )


def close_device_state(db: sqlite3.Connection, run_id: str) -> None:
    state = load_device_state(db, run_id)
    save_device_state(db, replace(state, closed=True))
