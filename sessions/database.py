from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3


class Conflict(Exception):
    """A valid request conflicts with existing business state."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL CHECK (revision > 0),
    title TEXT NOT NULL,
    bars TEXT NOT NULL,
    beat_length TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proofs (
    proof_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
    revision INTEGER NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (draft_id, revision)
);
CREATE TABLE IF NOT EXISTS editions (
    edition_id TEXT PRIMARY KEY,
    publish_id TEXT NOT NULL UNIQUE,
    proof_id TEXT NOT NULL REFERENCES proofs(proof_id)
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    opening_id TEXT NOT NULL UNIQUE,
    edition_id TEXT NOT NULL REFERENCES editions(edition_id),
    state TEXT NOT NULL CHECK (state IN ('active', 'waiting', 'closed'))
);
CREATE TABLE IF NOT EXISTS tempo_orders (
    order_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    beat_length TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tempo_orders_run ON tempo_orders(run_id);
CREATE TABLE IF NOT EXISTS devices (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    at TEXT NOT NULL,
    beat INTEGER NOT NULL CHECK (beat >= 0),
    phase TEXT NOT NULL,
    paused INTEGER NOT NULL CHECK (paused IN (0, 1)),
    closed INTEGER NOT NULL CHECK (closed IN (0, 1)),
    beat_length TEXT NOT NULL,
    source_order TEXT REFERENCES tempo_orders(order_id)
);
CREATE TABLE IF NOT EXISTS cues (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    seq INTEGER NOT NULL,
    edition_id TEXT NOT NULL REFERENCES editions(edition_id),
    beat INTEGER NOT NULL,
    bar INTEGER NOT NULL,
    bar_beat INTEGER NOT NULL,
    accent TEXT NOT NULL CHECK (accent IN ('strong', 'weak')),
    at TEXT NOT NULL,
    source_order TEXT REFERENCES tempo_orders(order_id),
    source_length TEXT NOT NULL,
    PRIMARY KEY (run_id, seq),
    UNIQUE (run_id, beat)
);
CREATE TABLE IF NOT EXISTS boundary_observations (
    application_seq INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE REFERENCES tempo_orders(order_id),
    run_id TEXT NOT NULL,
    beat_length TEXT NOT NULL,
    cue_seq INTEGER NOT NULL,
    FOREIGN KEY (run_id, cue_seq) REFERENCES cues(run_id, seq)
);
CREATE TABLE IF NOT EXISTS tempo_receipts (
    order_id TEXT PRIMARY KEY REFERENCES tempo_orders(order_id),
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    beat_length TEXT NOT NULL,
    at TEXT NOT NULL,
    beat INTEGER NOT NULL,
    phase TEXT NOT NULL,
    application_seq INTEGER NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS tempo_receipts_run
    ON tempo_receipts(run_id, application_seq);
CREATE TABLE IF NOT EXISTS close_requests (
    close_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id)
);
CREATE TABLE IF NOT EXISTS books (
    book_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id),
    close_id TEXT NOT NULL UNIQUE REFERENCES close_requests(close_id),
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shared_cue_sheets (
    shared_id TEXT PRIMARY KEY,
    policy TEXT NOT NULL CHECK (policy IN ('first_arrival', 'b_priority')),
    at TEXT NOT NULL,
    a_run_id TEXT NOT NULL REFERENCES runs(run_id),
    a_beat INTEGER NOT NULL CHECK (a_beat >= 1),
    a_accent TEXT NOT NULL CHECK (a_accent IN ('strong', 'weak')),
    b_run_id TEXT NOT NULL REFERENCES runs(run_id),
    b_beat INTEGER NOT NULL CHECK (b_beat >= 1),
    b_accent TEXT NOT NULL CHECK (b_accent IN ('strong', 'weak'))
);
CREATE TABLE IF NOT EXISTS shared_cue_sides (
    shared_id TEXT NOT NULL REFERENCES shared_cue_sheets(shared_id),
    side TEXT NOT NULL CHECK (side IN ('a', 'b')),
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    beat INTEGER NOT NULL CHECK (beat >= 1),
    state TEXT NOT NULL CHECK (state IN ('pending', 'heard', 'missed', 'separated')),
    arrived_at TEXT,
    sound_id TEXT,
    PRIMARY KEY (shared_id, side),
    UNIQUE (run_id)
);
CREATE TABLE IF NOT EXISTS shared_sounds (
    sound_id TEXT PRIMARY KEY,
    shared_id TEXT NOT NULL REFERENCES shared_cue_sheets(shared_id),
    at TEXT NOT NULL,
    accent TEXT NOT NULL CHECK (accent IN ('strong', 'weak')),
    origin_run_id TEXT NOT NULL REFERENCES runs(run_id),
    origin_beat INTEGER NOT NULL CHECK (origin_beat >= 1),
    origin_seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shared_local_actions (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    action_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('advance', 'pause', 'resume')),
    at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('waiting', 'applied')),
    response TEXT NOT NULL,
    pending_beat INTEGER,
    pending_at TEXT,
    PRIMARY KEY (run_id, action_id)
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = path
        with closing(self._connect()) as db:
            db.executescript('BEGIN IMMEDIATE;\n' + _SCHEMA + '\nCOMMIT;')

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        return db

    @contextmanager
    def _transaction(self, begin: str):
        with closing(self._connect()) as db, db:
            db.execute(begin)
            yield db

    def read(self):
        return self._transaction('BEGIN')

    def write(self):
        return self._transaction('BEGIN IMMEDIATE')
