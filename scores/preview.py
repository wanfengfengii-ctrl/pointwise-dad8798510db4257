from dataclasses import asdict, dataclass
from fractions import Fraction
import json
import sqlite3

from scores.drafts import save_draft
from scores.durations import encode_rational, parse_beat_length, parse_rational
from scores.meter import Bar, ScoreBeat, build_beat_map, normalize_bars


@dataclass(frozen=True)
class Proof:
    proof_id: str
    draft_id: str
    revision: int
    title: str
    bars: tuple[Bar, ...]
    beat_length: Fraction
    beat_map: tuple[ScoreBeat, ...]
    bar_starts: tuple[Fraction, ...]

    def as_dict(self):
        return {
            'proof_id': self.proof_id, 'draft_id': self.draft_id, 'revision': self.revision,
            'title': self.title, 'bars': [bar.as_dict() for bar in self.bars],
            'beat_length': encode_rational(self.beat_length),
            'beat_map': [asdict(beat) for beat in self.beat_map],
            'bar_starts': [encode_rational(at) for at in self.bar_starts],
            'total_beats': len(self.beat_map),
            'duration': encode_rational(len(self.beat_map) * self.beat_length),
        }


def _decode(payload: str) -> Proof:
    data = json.loads(payload)
    return Proof(
        data['proof_id'], data['draft_id'], data['revision'], data['title'],
        normalize_bars(data['bars']), parse_beat_length(data['beat_length']),
        tuple(ScoreBeat(**beat) for beat in data['beat_map']),
        tuple(parse_rational(at) for at in data['bar_starts']),
    )


def make_preview(db: sqlite3.Connection, draft_id: str, title: str,
                 bars: object, beat_length: object) -> Proof:
    draft = save_draft(db, draft_id, title, bars, beat_length)
    proof_id = f'proof-{draft.draft_id}:{draft.revision}'
    previous = db.execute('SELECT payload FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if previous is not None:
        return _decode(previous['payload'])
    starts = []
    at = Fraction(0)
    for bar in draft.bars:
        starts.append(at)
        at += bar.beats * draft.beat_length
    proof = Proof(
        proof_id, draft.draft_id, draft.revision, draft.title, draft.bars,
        draft.beat_length, build_beat_map(draft.bars), tuple(starts),
    )
    db.execute('INSERT INTO proofs VALUES (?, ?, ?, ?)', (
        proof.proof_id, proof.draft_id, proof.revision, json.dumps(proof.as_dict()),
    ))
    return proof


def read_preview(db: sqlite3.Connection, proof_id: str) -> Proof:
    row = db.execute('SELECT payload FROM proofs WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise KeyError('unknown proof_id')
    return _decode(row['payload'])
