"""SQLite access. One connection on one worker thread, so the event loop never blocks."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import TypeVar

MIGRATIONS = Path(__file__).parent / "migrations"
T = TypeVar("T")


class Connection(sqlite3.Connection):
    """`shelf` is the workspace whose Library the work at hand is about, or "*" for all of them. See library.on. Without one, no query
    about the Library works, so that nobody sees what is not theirs because a check was forgotten."""

    shelf: str | None = None
    shared: str | None = None  # Where "All workspaces" of its owner is, if this workspace has it.


def with_shelves(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Gives the queries of the Library their functions."""

    def here() -> str:
        if not conn.shelf or conn.shelf == "*":
            raise RuntimeError("Say whose Library this is about")
        return conn.shelf

    def on_shelf(workspace: str) -> bool:
        if not conn.shelf:
            raise RuntimeError("Say whose Library this is about")
        return conn.shelf == "*" or workspace in (conn.shelf, conn.shared)

    def spot(path: str) -> str:
        """Where something with this path is kept. Nowhere when it cannot be here, see library.may."""
        from .library import in_shared

        return conn.shared or "" if in_shared(path) else here() if conn.shelf != conn.shared else ""

    conn.create_function("here", 0, here)
    conn.create_function("on_shelf", 1, on_shelf)
    conn.create_function("spot", 1, spot)
    return conn


# Settings and the like. Chats that are not saved use the same ones as all others.
SHARED = (
    "settings",
    "user_settings",
    "tool_permissions",
    "requests",
    "energy",
    "library_versions",
    "library_items",
    "library_folders",
    "library_places",
    "library_order",
    "library_drafts",
    "library_gone",
    "picture_info",
    "knowledge",
    "knowledge_indexed",
    "knowledge_sections",
    "workspaces",
    "mounts",
    "folders",
    "users",
    "sessions",
    "shares",
    "link_visits",
    "link_days",
    "links",
    "looks",
    "workspace_looks",
    "workspace_pages",
    "drafts",
    "invites",
    "place_memories",
    "made_times",
)
# Whether the work at hand is about a chat that is only in memory. Tasks inherit it from the request that started them.
_unsaved: ContextVar[bool] = ContextVar("unsaved", default=False)


def look_in_memory(on: bool) -> None:
    """For the rest of the task at hand."""
    _unsaved.set(on)


@contextmanager
def unsaved(on: bool = True):
    before = _unsaved.set(on)
    try:
        yield
    finally:
        _unsaved.reset(before)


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
        self._memory: sqlite3.Connection | None = None  # Chats that are gone when the app closes.

    def _open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = with_shelves(sqlite3.connect(self.path, isolation_level=None, factory=Connection))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            fresh = conn.execute("PRAGMA user_version").fetchone()[0] == 0
            migrate(conn, self.path)
            if fresh:  # It was called "My chats" when the migration was written. Those who have it keep their name.
                conn.execute("UPDATE workspaces SET name = 'Home' WHERE id = 'default'")
        except BaseException:
            conn.close()
            raise
        self._conn = conn
        self._memory = self._open_memory()

    def _open_memory(self) -> sqlite3.Connection:
        """The same tables in memory, so that all the code for chats works there too. Names that are not in it, such as
        `settings`, are found in the file, which is attached as `disk`."""
        conn = with_shelves(sqlite3.connect(":memory:", isolation_level=None, factory=Connection))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store = MEMORY")
        migrate(conn, self.path)
        for table in SHARED:
            conn.execute(f"DROP TABLE {table}")
        # What only these chats have: "chat" or "aside", the chat an aside belongs to, and its last copied message.
        for column in ("temporary TEXT NOT NULL DEFAULT 'chat'", "origin TEXT", "starts_after TEXT"):
            conn.execute(f"ALTER TABLE chats ADD COLUMN {column}")
        conn.execute("ATTACH DATABASE ? AS disk", (str(self.path),))
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA disk.synchronous = NORMAL")
        return conn

    async def open(self) -> None:
        await asyncio.get_running_loop().run_in_executor(self._pool, self._open)

    async def run(self, fn: Callable[..., T], *args, **kwargs) -> T:
        """Run fn(conn, ...) in one transaction on the database thread. Which chats it sees is said by `unsaved`."""
        in_memory = _unsaved.get()

        def work() -> T:
            conn = self._memory if in_memory else self._conn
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
            finally:
                conn.shelf = None

        return await asyncio.get_running_loop().run_in_executor(self._pool, work)

    async def run_both(self, fn: Callable[..., T], *args) -> tuple[T, T]:
        """For the saved chats, and for those in memory."""
        with unsaved(False):
            saved = await self.run(fn, *args)
        with unsaved():
            return saved, await self.run(fn, *args)

    async def is_unsaved(self, id: str) -> bool:
        """Whether this chat, message or queued message is only in memory."""
        with unsaved():
            return await self.run(
                lambda c: any(
                    c.execute(f"SELECT 1 FROM main.{table} WHERE id = ?", (id,)).fetchone()
                    for table in ("chats", "messages", "queue")
                )
            )

    async def close(self) -> None:
        if self._conn is not None:
            for conn in (self._memory, self._conn):
                await asyncio.get_running_loop().run_in_executor(self._pool, conn.close)
            self._conn = None
        self._pool.shutdown()
