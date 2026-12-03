import sqlite3

from player.state import create_device_state
from scores.editions import Edition, read_edition
from sessions.database import Conflict
from sessions.lifecycle import Run, read_by_opening, record_run


def open_run(db: sqlite3.Connection, edition_id: str, opening_id: str) -> tuple[Run, Edition]:
    previous = read_by_opening(db, opening_id)
    if previous is not None:
        if previous.edition_id != edition_id:
            raise Conflict('opening_id already binds another edition')
        return previous, read_edition(db, previous.edition_id)
    edition = read_edition(db, edition_id)
    run = record_run(db, opening_id, edition.edition_id)
    create_device_state(db, run.run_id, edition)
    return run, edition
