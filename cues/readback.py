from dataclasses import replace
import sqlite3

from cues.history import Cue, read_history
from sessions.lifecycle import read_run


def shared_side_link(db: sqlite3.Connection, run_id: str):
    """Return the shared-cue side row for a run, or None."""
    return db.execute(
        '''SELECT shared_id, side, beat, state, arrived_at, sound_id
           FROM shared_cue_sides WHERE run_id = ?''', (run_id,),
    ).fetchone()


def attach_shared_sound(db: sqlite3.Connection, run_id: str, cues: list[Cue]) -> list[Cue]:
    """Link recognized shared designated beats to the unique shared sound id."""
    row = shared_side_link(db, run_id)
    if row is None or row['state'] != 'heard' or not row['sound_id']:
        return list(cues)
    return [
        replace(cue, sound_id=row['sound_id'])
        if cue.position.beat == row['beat'] and cue.sound_id is None else cue
        for cue in cues
    ]


def read_heard(db: sqlite3.Connection, run_id: str) -> list[Cue]:
    read_run(db, run_id)
    return attach_shared_sound(db, run_id, read_history(db, run_id))
