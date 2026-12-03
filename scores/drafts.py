from dataclasses import dataclass
from fractions import Fraction
import json
import sqlite3

from scores.durations import encode_rational, parse_beat_length
from scores.meter import Bar, normalize_bars


@dataclass(frozen=True)
class Draft:
    draft_id: str
    revision: int
    title: str
    bars: tuple[Bar, ...]
    beat_length: Fraction


def read_draft(db: sqlite3.Connection, draft_id: str) -> Draft | None:
    row = db.execute('SELECT * FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        return None
    return Draft(
        row['draft_id'], row['revision'], row['title'],
        normalize_bars(json.loads(row['bars'])), parse_beat_length(row['beat_length']),
    )


def save_draft(db: sqlite3.Connection, draft_id: str, title: str,
               bars: object, beat_length: object) -> Draft:
    normalized = normalize_bars(bars)
    length = parse_beat_length(beat_length)
    previous = read_draft(db, draft_id)
    if previous and (previous.title, previous.bars, previous.beat_length) == (
        title, normalized, length,
    ):
        return previous
    revision = previous.revision + 1 if previous else 1
    db.execute(
        '''INSERT INTO drafts (draft_id, revision, title, bars, beat_length)
           VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(draft_id) DO UPDATE SET revision = excluded.revision,
               title = excluded.title, bars = excluded.bars, beat_length = excluded.beat_length''',
        (draft_id, revision, title, json.dumps([bar.as_dict() for bar in normalized]),
         encode_rational(length)),
    )
    return Draft(draft_id, revision, title, normalized, length)
