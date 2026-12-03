import sqlite3

from archive.book import FrozenBook, decode_book, encode_book
from sessions.database import Conflict


def record_pending_close(db: sqlite3.Connection, close_id: str, run_id: str) -> None:
    previous = find_close_request(db, close_id)
    if previous is None:
        db.execute('INSERT INTO close_requests VALUES (?, ?)', (close_id, run_id))
    elif previous != run_id:
        raise Conflict('close_id already binds another run')


def store_frozen_book(db: sqlite3.Connection, book: FrozenBook) -> None:
    db.execute('INSERT INTO books VALUES (?, ?, ?, ?)', (
        book.book_id, book.run_id, book.close_id, encode_book(book),
    ))


def find_close_request(db: sqlite3.Connection, close_id: str) -> str | None:
    row = db.execute('SELECT run_id FROM close_requests WHERE close_id = ?', (close_id,)).fetchone()
    return row['run_id'] if row is not None else None


def read_frozen_book(db: sqlite3.Connection, book_id: str) -> FrozenBook | None:
    row = db.execute('SELECT payload FROM books WHERE book_id = ?', (book_id,)).fetchone()
    return decode_book(row['payload']) if row is not None else None
