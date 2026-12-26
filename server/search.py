"""Finds text in chat titles and messages, in every version of a message."""

from __future__ import annotations

import sqlite3
from typing import Any

LIMIT = 60
PER_CHAT = 3
BEFORE, AFTER = 30, 110


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def snippet(text: str, words: list[str]) -> str:
    """The text around the first match, on one line."""
    lowered = text.lower()
    found = [at for word in words if (at := lowered.find(word.lower())) >= 0]
    at = min(found, default=0)
    start = max(0, at - BEFORE)
    piece = " ".join(text[start:at + AFTER].split())
    return ("…" if start else "") + piece + ("…" if at + AFTER < len(text) else "")


def search(c: sqlite3.Connection, query: str) -> list[dict[str, Any]]:
    """Chats holding all the words, newest first, each with its latest matching messages."""
    words = query.split()[:10]
    if not words:
        return []
    # The index needs three letters. Shorter words are looked for in what the longer ones found.
    long, short = [w for w in words if len(w) >= 3], [w for w in words if len(w) < 3]
    where, values = ["1"], []
    if long:
        where.append("message_search MATCH ?")
        values.append(" AND ".join('"' + w.replace('"', '""') + '"' for w in long))
    for word in short:
        where.append("s.text LIKE ? ESCAPE '\\'")
        values.append(_like(word))
    rows = c.execute(
        f"""SELECT * FROM (
                SELECT m.id, m.role, m.chat_id, s.text, m.seq,
                       row_number() OVER (PARTITION BY m.chat_id ORDER BY m.seq DESC) AS place
                FROM message_search s JOIN messages m ON m.seq = s.rowid WHERE {' AND '.join(where)}
            ) WHERE place <= ? ORDER BY seq DESC LIMIT ?""",
        (*values, PER_CHAT, LIMIT),
    ).fetchall()
    titles = c.execute(
        f"SELECT id FROM chats WHERE {' AND '.join(['title LIKE ? ESCAPE ?'] * len(words))} ORDER BY updated_at DESC LIMIT ?",
        [v for w in words for v in (_like(w), "\\")] + [LIMIT],
    ).fetchall()
    hits: dict[str, list[dict[str, Any]]] = {r["id"]: [] for r in titles}
    for r in rows:
        hits.setdefault(r["chat_id"], []).append({"id": r["id"], "role": r["role"], "snippet": snippet(r["text"], words)})
    out = []
    for chat_id, messages in hits.items():
        chat = c.execute("SELECT title, updated_at FROM chats WHERE id = ?", (chat_id,)).fetchone()
        out.append({"chat_id": chat_id, "title": chat["title"], "updated_at": chat["updated_at"], "messages": messages})
    return sorted(out, key=lambda chat: -chat["updated_at"])
