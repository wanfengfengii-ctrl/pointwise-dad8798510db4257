from dataclasses import dataclass
import sqlite3

from sessions.database import Conflict


@dataclass(frozen=True)
class Run:
    run_id: str
    opening_id: str
    edition_id: str
    state: str


def record_run(db: sqlite3.Connection, opening_id: str, edition_id: str) -> Run:
    run = Run(f'run-{opening_id}', opening_id, edition_id, 'active')
    db.execute('INSERT INTO runs VALUES (?, ?, ?, ?)', (
        run.run_id, run.opening_id, run.edition_id, run.state,
    ))
    return run


def read_run(db: sqlite3.Connection, run_id: str) -> Run:
    row = db.execute('SELECT * FROM runs WHERE run_id = ?', (run_id,)).fetchone()
    if row is None:
        raise KeyError('unknown run_id')
    return Run(**dict(row))


def read_by_opening(db: sqlite3.Connection, opening_id: str) -> Run | None:
    row = db.execute('SELECT * FROM runs WHERE opening_id = ?', (opening_id,)).fetchone()
    return Run(**dict(row)) if row is not None else None


def mark_waiting_to_close(db: sqlite3.Connection, run_id: str) -> None:
    if read_run(db, run_id).state == 'closed':
        raise Conflict('rehearsal is closed')
    db.execute('UPDATE runs SET state = ? WHERE run_id = ?', ('waiting', run_id))


def finish_run(db: sqlite3.Connection, run_id: str) -> None:
    db.execute('UPDATE runs SET state = ? WHERE run_id = ?', ('closed', run_id))
