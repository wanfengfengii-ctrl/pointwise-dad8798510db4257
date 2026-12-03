import sqlite3

from cues.accent import classify_beat
from cues.history import Cue, append_cue
from cues.source import CueSource
from player.phase import BeatBoundary
from scores.editions import Edition


def emit_cue(db: sqlite3.Connection, run_id: str, edition: Edition,
             boundary: BeatBoundary, source: CueSource) -> Cue | None:
    position = classify_beat(edition.proof.beat_map, boundary.beat)
    return append_cue(db, run_id, edition.edition_id, position, boundary.at, source)
