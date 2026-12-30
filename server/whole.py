"""Files that stand in a chat word for word, however long they are.

A file part of a message with `whole` goes along in full, and with `keep` it also stays when its message is replaced by notes or left
out: `compaction.numbered` then puts it in front. It is one version of the file, `version`, so that the model does not have to read
everything again when it is changed in the Library. Articles that every chat gets are marked at the item (`always`) and stand in the
system message. Nothing here is ever cut: what does not fit is not sent, see `check`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import attachments, compaction, context, library, store
from .llm import LLMError

if TYPE_CHECKING:
    from .agent import Request

Conn = sqlite3.Connection
FULL = """## Articles in full

The user wants you to always have these articles of the Knowledge Base whole. This is all of them, so you need not open them.

"""


# --- in a message ---------------------------------------------------------


def _newest(c: Conn, id: str, place: str) -> str | None:
    """The version of an item that is there now, in this Library."""
    row = c.execute(
        """SELECT v.id FROM library_versions v JOIN library_items i ON i.id = v.item_id
        WHERE i.id = ? AND i.workspace_id IN (?, ?) AND i.kind = 'text' ORDER BY v.seq DESC LIMIT 1""",
        (id, *library.both(c, place)),
    ).fetchone()
    return row and row["id"]


def marked(
    files: list[dict[str, Any]], named: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Files of a message without the marks for what its text names, and what is named with them."""
    marks = {p["id"]: p for p in files if p["type"] == "whole"}
    return [p for p in files if p["type"] != "whole"], [
        {**p, "whole": True, **({"keep": True} if m.get("keep") else {})}
        if p["type"] == "file" and (m := marks.get(p.get("id")))
        else p
        for p in named
    ]


def stamp(c: Conn, folder: Path, parts: list[dict[str, Any]], chat_id: str) -> list[dict[str, Any]]:
    """Notes which version of the Library a whole file is."""
    out, place = [], library.place_of(c, chat_id)
    for p in parts:
        if p["type"] == "file" and p.get("whole") and p.get("id") and (version := _newest(c, p["id"], place)):
            try:
                p = {**p, "version": version if library.read(folder, version) == p["text"] else ""}
            except store.NotFound:
                pass
        out.append(p)
    return out


def tell_newer(c: Conn, chat_id: str, messages: list[dict[str, Any]]) -> None:
    """Marks whole files that were changed in the Library since, for the page only."""
    place = None
    for m in messages:
        if m["role"] != "user" or not any(p.get("whole") and "version" in p for p in m["parts"]):
            continue
        place = place or library.place_of(c, chat_id)
        m["parts"] = [
            {**p, "newer": True}
            if p.get("whole") and "version" in p and (now := _newest(c, p["id"], place)) and now != p["version"]
            else p
            for p in m["parts"]
        ]


def tell_prompt(c: Conn, message_id: str, id: str, told: bool) -> None:
    """Whether the model gets how a picture of a sent message was made."""
    parts = store.get_message(c, message_id)["parts"]
    part = next((p for p in parts if p["type"] == "image" and p.get("id") == id and p.get("prompt")), None)
    if not part:
        raise store.NotFound("This picture is not in the message any more")
    new = {**{k: v for k, v in part.items() if k != "told"}, **({"told": True} if told else {})}
    store.update_message(c, message_id, parts=[new if p is part else p for p in parts])


def change(
    c: Conn, folder: Path, message_id: str, id: str, user: str, whole: bool | None, keep: bool | None, newest: bool
) -> None:
    """What the user chose for one file of a message that was sent."""
    message = store.get_message(c, message_id)
    chat_id = message["chat_id"]
    part = next((p for p in message["parts"] if p["type"] == "file" and p.get("id") == id), None)
    if not part:
        raise store.NotFound("This file is not in the message any more")
    if whole is False:
        part = {k: v for k, v in part.items() if k not in ("whole", "keep", "version")}
        if not store.get_chat(c, chat_id)["temporary"]:
            part = library.shortened(c, [part], chat_id)[0]
    else:
        if keep is not None:
            part = {**part, "keep": keep}
        if whole or keep:
            part["whole"] = True
        if newest or part.get("whole") and part.get("size"):
            with library.on(
                c, library.open_to(c, chat_id, user)
            ):  # Only the owner of a Library can bring in what is in it.
                item = library.find(c, id)
                part = {k: v for k, v in part.items() if k != "size"} | {
                    "text": library.read(folder, item["version"]),
                    "version": item["version"],
                }
            if not part.get("whole"):
                part = library.shortened(c, [part], chat_id)[0]
        elif part.get("whole") and "version" not in part:
            part = stamp(c, folder, [part], chat_id)[0]
    if not part.get("keep"):
        part.pop("keep", None)
    store.update_message(
        c, message_id, parts=[part if p["type"] == "file" and p.get("id") == id else p for p in message["parts"]]
    )


# --- in every chat --------------------------------------------------------


def section(articles: list[dict[str, Any]]) -> str:
    said = [
        '<article name="{}" id="{}">\n{}\n</article>'.format(a["path"].replace('"', "'"), a["id"], a["text"])
        for a in articles
    ]
    return FULL + "\n\n".join(said) if said else ""


# --- whether it fits ------------------------------------------------------


def files_of(messages: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        f"{p.get('id')} {len(p['text'])}": p
        for m in messages
        for p in m["parts"]
        if p["type"] == "file" and p.get("whole")
    }


def fixed(request: Request) -> float:
    """Tokens that no notes can win back, because these files stay as they are."""
    kept = {k: p for k, p in files_of([*(m for _, m in request.pins), *request.path]).items() if p.get("keep")}
    return sum(context.estimate_tokens(p["text"]) for p in [*kept.values(), *request.articles]) * request.scale


def check(request: Request, at: int, parts: list[dict[str, Any]]) -> None:
    """All or nothing: with a whole file that does not fit, nothing is sent."""
    length = request.context_length
    if not length:
        return
    there = [
        *request.articles,
        *files_of(
            [
                *(m for _, m in [*request.pins, *compaction.numbered(request.path[:at], request.covered)]),
                *request.path[at:],
            ]
        ).values(),
    ]
    if not there:
        return
    over = request.tokens(at, len(request.path), parts) - (
        length - context.reply_room(length, request.body.get("max_tokens"))
    )
    if over <= 0:
        return
    tokens = sum(context.estimate_tokens(p["text"]) for p in there) * request.scale
    what = f"“{attachments.title(there[0])}” takes" if len(there) == 1 else f"The {len(there)} whole files take"
    raise LLMError(
        "whole_too_large",
        f"{what} about {round(tokens):,} tokens, {round(over):,} more than is free. A whole file is never cut, so nothing was sent.",
    )
