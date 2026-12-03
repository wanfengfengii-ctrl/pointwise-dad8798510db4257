import sqlite3

from cues.history import Cue, read_history
from sessions.lifecycle import read_run


def read_heard(db: sqlite3.Connection, run_id: str) -> list[Cue]:
    read_run(db, run_id)
    return read_history(db, run_id)
