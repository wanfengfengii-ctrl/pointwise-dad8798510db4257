from dataclasses import dataclass
from fractions import Fraction
import sqlite3

from cues.accent import CuePosition
from cues.source import CueSource
from scores.durations import encode_rational, parse_beat_length, parse_rational


@dataclass(frozen=True)
class Cue:
    run_id: str
    seq: int
    edition_id: str
    position: CuePosition
    at: Fraction
    source: CueSource
    sound_id: str | None = None

    def as_dict(self):
        data = {
            'run_id': self.run_id, 'seq': self.seq, 'edition_id': self.edition_id,
            'beat': self.position.beat, 'bar': self.position.bar,
            'bar_beat': self.position.bar_beat, 'accent': self.position.accent,
            'at': encode_rational(self.at), 'source': self.source.as_dict(),
        }
        if self.sound_id is not None:
            data['sound_id'] = self.sound_id
        return data


def _cue(row: sqlite3.Row) -> Cue:
    return Cue(
        row['run_id'], row['seq'], row['edition_id'],
        CuePosition(row['beat'], row['bar'], row['bar_beat'], row['accent']),
        parse_rational(row['at']), CueSource(row['source_order'], parse_beat_length(row['source_length'])),
    )


def append_cue(db: sqlite3.Connection, run_id: str, edition_id: str, position: CuePosition,
               at: Fraction, source: CueSource) -> Cue | None:
    old = db.execute('SELECT * FROM cues WHERE run_id = ? AND beat = ?', (
        run_id, position.beat,
    )).fetchone()
    if old is not None:
        if _cue(old) != Cue(run_id, old['seq'], edition_id, position, at, source):
            raise RuntimeError('conflicting facts for an existing cue')
        return None
    seq = db.execute('SELECT COALESCE(MAX(seq), 0) + 1 FROM cues WHERE run_id = ?', (
        run_id,
    )).fetchone()[0]
    db.execute('INSERT INTO cues VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (
        run_id, seq, edition_id, position.beat, position.bar, position.bar_beat, position.accent,
        encode_rational(at), source.order_id, encode_rational(source.beat_length),
    ))
    return Cue(run_id, seq, edition_id, position, at, source)


def read_history(db: sqlite3.Connection, run_id: str) -> list[Cue]:
    return [_cue(row) for row in db.execute('SELECT * FROM cues WHERE run_id = ? ORDER BY seq', (
        run_id,
    ))]
