import sqlite3

from archive.book import FrozenBook
from archive.storage import read_frozen_book


def get_book(db: sqlite3.Connection, book_id: str) -> FrozenBook:
    book = read_frozen_book(db, book_id)
    if book is None:
        raise KeyError('unknown book_id')
    return book
