"""Ids of what plugins made, such as `forge:fox-snow-2`, and of pictures the user attached, such as `img:3`. `#forge:fox-snow-2` in a message means that picture.

An id stays with its result for good, also in branches and exports. The first part is the plugin, so each one has its own names.
"""

from __future__ import annotations

import json
import re
import sqlite3
from itertools import count
from typing import Any

TAG = re.compile(r"(?<![\w/#&])#([a-z][\w-]*):([^\W_][\w-]*)(?:\.(\d{1,3})(?!\w))?")

LIBRARY = ("lib", "kb")  # Kinds of library_tags.py.
IMAGE = "img"  # Pictures the user attached to this chat, by their number.
TAKEN = (*LIBRARY, IMAGE)  # No plugin can have these.


def titles(messages: list[dict[str, Any]]) -> dict[str, str]:
    """What the messages call the things of the Library they name, by id."""
    return {
        p["tag"].split(":")[1]: p["about"]["title"]
        for m in messages
        for p in m["parts"]
        if p["type"] == "context" and str(p.get("tag")).startswith(("lib:", "kb:")) and p["about"]["title"]
    }


def readable(text: str, names: dict[str, str]) -> str:
    """The text with names in place of ids, where nobody can look them up."""
    return TAG.sub(lambda m: f"#{m[1]}:{names[m[2]]}" if m[1] in LIBRARY and m[2] in names else m[0], text)


def usable(extra: dict[str, Any]) -> bool:
    """Whether there is something to show and to name: all of it, or how far it got before it was stopped or failed (`partial`)."""
    return extra["status"] == "done" or bool(extra.get("partial"))


def unfinished(extra: dict[str, Any]) -> str:
    if not extra.get("partial"):
        return ""
    why = (
        "the user stopped it"
        if extra.get("stopped")
        else f"it failed ({extra['note']})"
        if extra.get("note")
        else "it was stopped"
    )
    return f"This picture is NOT finished: {why} while it was being made, so this is only how far it got. Blur, noise and missing details can come from that."


def facts(extra: dict[str, Any]) -> list[str]:
    out = [f"{k}: {v}" for k, v in (extra.get("data") or {}).items()]
    if extra.get("from"):
        out.insert(0, "Edited from: " + ", ".join(f"#{p['tag']}" for p in extra["from"]))
    if extra.get("seconds") is not None:
        out.append(f"Time taken, with waiting: {extra['seconds']} s")
    return out


def _slug(name: str) -> str:
    return re.sub(r"[\W_]+", "-", name.lower()).strip("-")[:40].strip("-") or "picture"


def _all(c: sqlite3.Connection, chat_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Every result in a chat with its message, oldest first."""
    rows = c.execute(
        "SELECT id, extras FROM messages WHERE chat_id = ? AND extras IS NOT NULL ORDER BY seq", (chat_id,)
    )
    return [(r["id"], e) for r in rows for e in json.loads(r["extras"]) or []]


def _next(c: sqlite3.Connection, chat_id: str, name: str, there: int, many: int = 1) -> int:
    """The first of `many` new numbers for this name. `there` is the highest one that is still to be seen in the chat, for what is older than the table or was copied from another chat."""
    row = c.execute("SELECT last FROM picture_numbers WHERE chat_id = ? AND name = ?", (chat_id, name)).fetchone()
    first = max(row["last"] if row else 0, there) + 1
    c.execute(
        "INSERT OR REPLACE INTO picture_numbers(chat_id, name, last) VALUES (?, ?, ?)",
        (chat_id, name, first + many - 1),
    )
    return first


def many_of(extra: dict[str, Any]) -> int:
    """How many pictures it is going to be, as far as its plugin says."""
    return (extra.get("again") or {}).get("many") or 1


def _more(c: sqlite3.Connection, chat_id: str, run: str, many: int) -> int:
    """The first of `many` new numbers for pictures behind the name of a card: 2 for forge:fox-1.2."""
    there = (
        picture.rpartition(".") for _, e in _all(c, chat_id) if e.get("tag") for picture in (e["tag"], *of_images(e))
    )
    named = re.compile(rf"#{re.escape(run)}\.(\d{{1,3}})(?!\w)")
    counted = c.execute("SELECT 1 FROM picture_numbers WHERE chat_id = ? AND name = ?", (chat_id, f"{run}.")).fetchone()
    # A copy of a chat has no count, and can still name what was deleted. Elsewhere a name in a text says nothing: a model can make one up.
    texts = (
        []
        if counted
        else c.execute("SELECT parts FROM messages WHERE chat_id = ? AND instr(parts, ?)", (chat_id, f"#{run}."))
    )
    return _next(
        c,
        chat_id,
        f"{run}.",
        max(
            [
                1,
                *(int(n) for whole, _, n in there if whole == run),
                *(int(n) for r in texts for n in named.findall(r["parts"])),
            ]
        ),
        many,
    )


def new(c: sqlite3.Connection, chat_id: str, extra: dict[str, Any], beside: list[dict[str, Any]] | None = None) -> str:
    """The next id for the name of its prompt. A number is never given again, whatever was deleted.
    `beside` is what else its message has: one more start at the same card goes on with the pictures of that card, so after forge:fox-1.1 comes forge:fox-1.2, which is then its id."""
    base = f"{extra['plugin']}:{_slug(str(extra.get('named') or extra.get('label') or ''))}"
    same = (
        e["tag"].partition(".")[0]
        for e in beside or []
        if extra.get("source") and e.get("source") == extra["source"] and e.get("tag")
    )
    if run := next((t for t in same if re.fullmatch(rf"{re.escape(base)}-\d{{1,6}}", t)), None):
        first = _more(c, chat_id, run, many_of(extra))
        if first + many_of(extra) <= 1000:  # More digits are no id, see TAG.
            return f"{run}.{first}"
    own = re.compile(rf"{re.escape(base)}-(\d{{1,6}})(?![\w-])")
    texts = [str(e.get("tag")) for _, e in _all(c, chat_id)] + [
        r["parts"]
        for r in c.execute("SELECT parts FROM messages WHERE chat_id = ? AND instr(parts, ?)", (chat_id, f"#{base}-"))
    ]
    run = f"{base}-{_next(c, chat_id, base, max((int(n) for t in texts for n in own.findall(t)), default=0))}"
    _next(c, chat_id, f"{run}.", 0, many_of(extra))
    return run


def fitted(c: sqlite3.Connection, chat_id: str, extra: dict[str, Any], kept: int) -> dict[str, Any]:
    """The finished one. When it became more pictures than numbers were `kept` for it, the others get theirs now."""
    over = len(extra["images"]) - kept
    if over <= 0 or extra.get("numbers"):
        return extra
    run, _, first = extra["tag"].partition(".")
    more = _more(c, chat_id, run, over)
    numbers = [*range(int(first or 1), int(first or 1) + kept), *range(more, more + over)]
    return extra if numbers == list(range(numbers[0], numbers[0] + len(numbers))) else {**extra, "numbers": numbers}


def _nameless(part: dict[str, Any]) -> bool:
    return part["type"] == "image" and not part.get("tag") and not part.get("named") and not part.get("made")


def number(c: sqlite3.Connection, chat_id: str, parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same parts, where each picture the user attached has a number of its own in this chat, for good."""
    if not any(_nameless(p) for p in parts):
        return parts
    rows = c.execute("SELECT parts FROM messages WHERE chat_id = ? AND instr(parts, 'img:')", (chat_id,))
    there = max((int(n) for r in rows for n in re.findall(r"\bimg:(\d{1,6})\b", r["parts"])), default=0)
    free = count(_next(c, chat_id, IMAGE, there, sum(map(_nameless, parts))))
    return [{**p, "tag": f"{IMAGE}:{next(free)}"} if _nameless(p) else p for p in parts]


def attached(messages: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The pictures the user put in these messages, by the name each has in the text, as if they were results."""
    return {
        tag: {
            "message": m["id"],
            "tag": tag,
            "id": p.get("id") or "",
            "label": p.get("name") or "Picture",
            "status": "done",
            "images": [p["url"]],
            "data": {},
        }
        for m in messages
        if m["role"] == "user"
        for p in m["parts"]
        if p["type"] == "image"
        and (tag := p.get("named") or (p.get("tag") if str(p.get("tag")).startswith(f"{IMAGE}:") else None))
    }


def _attached(c: sqlite3.Connection, chat_id: str) -> dict[str, dict[str, Any]]:
    rows = c.execute(
        "SELECT id, role, parts FROM messages WHERE chat_id = ? AND role = 'user' AND instr(parts, '\"image\"') ORDER BY seq",
        (chat_id,),
    )
    return attached([{**dict(r), "parts": json.loads(r["parts"])} for r in rows])


def give(c: sqlite3.Connection, chat_id: str, messages: list[dict[str, Any]]) -> None:
    """What is from before there were ids gets them."""
    for message in messages:
        if message["role"] == "user" and any(_nameless(p) for p in message["parts"]):
            message["parts"] = number(c, chat_id, message["parts"])
            c.execute(
                "UPDATE messages SET parts = ? WHERE id = ?",
                (json.dumps(message["parts"], ensure_ascii=False), message["id"]),
            )
    for message in messages:
        if any(e.get("plugin") and e["images"] and not e.get("tag") for e in message["extras"] or []):
            for extra in message["extras"]:
                if extra.get("plugin") and extra["images"] and not extra.get("tag"):
                    extra["tag"] = new(c, chat_id, extra)
                    c.execute(
                        "UPDATE messages SET extras = ? WHERE id = ?",
                        (json.dumps(message["extras"], ensure_ascii=False), message["id"]),
                    )


def numbers_of(extra: dict[str, Any]) -> list[int]:
    """The number of each picture. A result that is itself forge:fox-1.2 begins with 2."""
    first = int(str(extra.get("tag") or "").partition(".")[2] or 1)
    return extra.get("numbers") or list(range(first, first + len(extra["images"])))


def of_images(extra: dict[str, Any]) -> list[str]:
    """The id of each picture: forge:fox-2.1 is the first one of the second card of that name, and forge:fox-2.2 the next one made with it, by the same start or a later one. They keep their number when others are deleted.
    Without the last number it is what the first start made."""
    tag, images = extra.get("tag"), extra["images"]
    if not tag or tag.split(":")[0] in TAKEN:
        return [tag or ""] * len(images)
    return [f"{tag.partition('.')[0]}.{n}" for n in numbers_of(extra)]


def meant(c: sqlite3.Connection, chat_id: str, text: str) -> list[dict[str, Any]]:
    """The results a text names, once each: the tag, the message, the result and the pictures that are meant."""
    found: dict[str, tuple[str, str | None]] = {}
    for m in TAG.finditer(text):
        found.setdefault(m[0][1:].lower(), (f"{m[1]}:{m[2]}".lower(), m[3]))
    if not found:
        return []
    made = [(id, e) for id, e in _all(c, chat_id) if e.get("tag")]
    known = {e["tag"]: (id, e) for id, e in made} | {tag: (id, e) for id, e in made for tag in of_images(e)}
    if any(whole.startswith(f"{IMAGE}:") for whole, _ in found.values()):
        known |= {tag: (e["message"], e) for tag, e in _attached(c, chat_id).items() if tag.startswith(f"{IMAGE}:")}
    out = []
    for tag, (whole, number) in found.items():
        if not (one := known.get(tag) or known.get(whole)):
            continue
        message_id, extra = one
        images = list(zip(of_images(extra), extra["images"], strict=True))
        if number and images:
            images = [i for i in images if i[0] == tag]
            if not images:
                continue
        out.append({"tag": tag, "message": message_id, "extra": extra, "images": images})
    return out


def waits_for(c: sqlite3.Connection, chat_id: str, text: str) -> list[dict[str, Any]]:
    """Pictures a text names that are still being made. The message waits for them like for attached ones."""
    return [
        {
            "type": "made",
            "ref": True,
            "message": m["message"],
            "extra": m["extra"]["id"],
            "name": m["extra"]["label"][:200],
        }
        for m in meant(c, chat_id, text)
        if m["extra"]["status"] == "running"
    ]


def parts(c: sqlite3.Connection, chat_id: str, text: str) -> list[dict[str, Any]]:
    """What goes with a message that names pictures. The pictures themselves are only sent where the model has them no more, see prompt.py."""
    return [
        {
            "type": "context",
            "text": "\n".join(
                [
                    f"#{m['tag']} means the picture with that id, {'which the user attached:' if m['tag'].startswith(f'{IMAGE}:') else 'made from'} “{m['extra']['label'][:200]}”.",
                    *([unfinished(m["extra"]), *facts(m["extra"])] if m["extra"].get("partial") else []),
                ]
            ),
            "tag": m["tag"],
            "images": [url for _, url in m["images"]],
            "ids": [tag for tag, _ in m["images"]],
            "about": {
                "message": m["message"],
                "title": m["extra"]["label"][:200],
                "text": f"#{m['tag']}",
                "image": m["images"][0][1],
            },
        }
        for m in meant(c, chat_id, text)
        if m["images"]
    ]


class Unknown(Exception):
    """A name that stands for no picture, or for several. The text says what to name instead."""


def pictures(c: sqlite3.Connection, chat_id: str, names: list[str]) -> list[dict[str, str]]:
    """The one picture each name means, for something that works with the pictures themselves. Only those that are in this chat: a name is no address."""
    out, theirs = [], None
    for name in names:
        name = name.strip().lstrip("#")
        if not TAG.fullmatch(f"#{name}"):
            raise Unknown(f"“{name[:80]}” is no id of a picture. An id looks like #forge:fox-snow-2 or #{IMAGE}:3.")
        if name.split(":")[0] in LIBRARY:
            theirs = _attached(c, chat_id) if theirs is None else theirs
            found = theirs.get(name)
            images = [(name, found["images"][0])] if found else []
        else:
            of = next(iter(meant(c, chat_id, f"#{name}")), None)
            found, images = (of["extra"], of["images"]) if of else (None, [])
        if not found:
            raise Unknown(f"There is no picture #{name} in this chat.")
        if not images:
            raise Unknown(
                f"#{name} is not finished yet." if found["status"] == "running" else f"#{name} has no picture."
            )
        if len(images) > 1:
            raise Unknown(
                f"#{name} means {len(images)} pictures. Name one of them: {', '.join(f'#{t}' for t, _ in images)}."
            )
        out.append({"tag": images[0][0], "url": images[0][1], "label": found["label"][:200]})
    return out
