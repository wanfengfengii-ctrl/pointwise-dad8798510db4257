from dataclasses import dataclass
import sqlite3

from scores.drafts import read_draft
from scores.preview import Proof, read_preview
from sessions.database import Conflict


@dataclass(frozen=True)
class Edition:
    edition_id: str
    publish_id: str
    proof: Proof

    def as_dict(self):
        return {**self.proof.as_dict(), 'edition_id': self.edition_id, 'publish_id': self.publish_id}


def publish_edition(db: sqlite3.Connection, proof_id: str, publish_id: str) -> Edition:
    previous = db.execute('SELECT * FROM editions WHERE publish_id = ?', (publish_id,)).fetchone()
    if previous is not None:
        if previous['proof_id'] != proof_id:
            raise Conflict('publish_id already binds another proof')
        return read_edition(db, previous['edition_id'])
    proof = read_preview(db, proof_id)
    draft = read_draft(db, proof.draft_id)
    if draft is None or draft.revision != proof.revision:
        raise Conflict('proof has been superseded by a draft revision')
    edition_id = f'edition-{publish_id}'
    db.execute('INSERT INTO editions VALUES (?, ?, ?)', (edition_id, publish_id, proof_id))
    return Edition(edition_id, publish_id, proof)


def read_edition(db: sqlite3.Connection, edition_id: str) -> Edition:
    row = db.execute('SELECT * FROM editions WHERE edition_id = ?', (edition_id,)).fetchone()
    if row is None:
        raise KeyError('unknown edition_id')
    return Edition(row['edition_id'], row['publish_id'], read_preview(db, row['proof_id']))
