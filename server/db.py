"""SQLite access. One connection on one worker thread, so the event loop never blocks."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TypeVar

MIGRATIONS = Path(__file__).parent / "migrations"
T = TypeVar("T")


def load_migrations(folder: Path = MIGRATIONS) -> list[tuple[int, str]]:
    found = sorted((int(p.name.split("_")[0]), p.read_text(encoding="utf-8")) for p in folder.glob("*.sql"))
    if [n for n, _ in found] != list(range(1, len(found) + 1)):
        raise RuntimeError("Migration files must be numbered 001, 002, ... without gaps")
    return found


def migrate(conn: sqlite3.Connection, path: Path, migrations: list[tuple[int, str]] | None = None) -> None:
    migrations = load_migrations() if migrations is None else migrations
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    latest = len(migrations)
    if current > latest:
        raise RuntimeError(
            f"{path} was created by a newer version of CalHarness (schema {current}, this version knows {latest}). "
            "Update the app. Your data has not been changed."
        )
    if current == latest:
        return
    if current > 0:
        backup = path.with_name(f"{path.stem}.before-v{latest}.backup.db")
        if not backup.exists():
            target = sqlite3.connect(backup)
            try:
                conn.backup(target)
            finally:
                target.close()
    for number, sql in migrations[current:]:
        try:
            conn.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sqlite")
        self._conn: sqlite3.Connection | None = None

    def _open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            migrate(conn, self.path)
        except BaseException:
            conn.close()
            raise
        self._conn = conn

    async def open(self) -> None:
        await asyncio.get_running_loop().run_in_executor(self._pool, self._open)

    async def run(self, fn: Callable[..., T], *args, **kwargs) -> T:
        """Run fn(conn, ...) in one transaction on the database thread."""

        def work() -> T:
            conn = self._conn
            assert conn is not None
            conn.execute("BEGIN IMMEDIATE")
            try:
                result = fn(conn, *args, **kwargs)
                conn.execute("COMMIT")
                return result
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

        return await asyncio.get_running_loop().run_in_executor(self._pool, work)

    async def close(self) -> None:
        if self._conn is not None:
            await asyncio.get_running_loop().run_in_executor(self._pool, self._conn.close)
            self._conn = None
        self._pool.shutdown()
