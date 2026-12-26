"""SQLite storage for products and their price history."""

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    pattern TEXT,
    target TEXT
);
CREATE TABLE IF NOT EXISTS prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    amount TEXT NOT NULL,
    currency TEXT NOT NULL,
    checked_at TEXT NOT NULL
);
"""


class StorageError(Exception):
    """Invalid storage operation."""


class Storage:
    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript(SCHEMA)
        except sqlite3.Error:
            self._db.close()
            raise

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc_info) -> None:
        self._db.close()

    def add_product(
        self,
        name: str,
        url: str,
        pattern: Optional[str] = None,
        target: Optional[Decimal] = None,
    ) -> int:
        try:
            with self._db:
                cursor = self._db.execute(
                    "INSERT INTO products (name, url, pattern, target) VALUES (?, ?, ?, ?)",
                    (name, url, pattern, None if target is None else str(target)),
                )
        except sqlite3.IntegrityError:
            raise StorageError("esa URL ya está registrada") from None
        return cursor.lastrowid

    def products(self) -> List[sqlite3.Row]:
        return self._db.execute("SELECT * FROM products ORDER BY id").fetchall()

    def product(self, product_id: int) -> sqlite3.Row:
        row = self._db.execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        if row is None:
            raise StorageError(f"no existe el producto {product_id}")
        return row

    def remove_product(self, product_id: int) -> None:
        self.product(product_id)
        with self._db:
            self._db.execute("DELETE FROM products WHERE id = ?", (product_id,))

    def add_price(self, product_id: int, amount: Decimal, currency: str) -> None:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._db:
            self._db.execute(
                "INSERT INTO prices (product_id, amount, currency, checked_at)"
                " VALUES (?, ?, ?, ?)",
                (product_id, str(amount), currency, now),
            )

    def history(self, product_id: int) -> List[sqlite3.Row]:
        """Return prices from oldest to newest."""
        self.product(product_id)
        return self._db.execute(
            "SELECT checked_at, amount, currency FROM prices"
            " WHERE product_id = ? ORDER BY id",
            (product_id,),
        ).fetchall()

    def last_price(self, product_id: int) -> Optional[sqlite3.Row]:
        return self._db.execute(
            "SELECT amount, currency, checked_at FROM prices"
            " WHERE product_id = ? ORDER BY id DESC LIMIT 1",
            (product_id,),
        ).fetchone()
