"""What a message can name with `#`: pictures of the chat, and files, folders and Knowledge Bases of the Library. The same rules as tags.ts and named.ts.

A message keeps `#lib:<id>` or `#kb:<id>`, so nothing breaks when something gets another name. People read and write the name instead: `show` and `hide`
turn one into the other."""

from __future__ import annotations

import re
from typing import Any

from .chat import Message, clean, one_line

Item = dict[str, Any]
ID = re.compile(r"(?<![\w/#&])#(lib|kb):([^\W_][\w-]*)", re.A)
KIND = re.compile(r"(?<![\w/#&])#(lib|library|kb|knowledge):", re.I | re.A)
TAG = re.compile(r"(?<![\w/#&])#([a-z][\w-]*:[^\W_][\w-]*(?:\.\d{1,3}(?!\w))?)")
TYPED = re.compile(r"(?:^|[\s(\[“\"'])#([\w:./-]*)$")
KINDS = {"lib": "lib", "library": "lib", "kb": "kb", "knowledge": "kb"}


def with_names(items: list[Item]) -> list[Item]:
    """The last part of a path is enough, unless there are two of them."""
    last = [i["path"].rsplit("/", 1)[-1] for i in items]
    many = [n.lower() for n in last]
    twice = (
        {n for n in many if many.count(n) > 1}
        if len(many) < 3000
        else {n for n, count in _counted(many).items() if count > 1}
    )
    return [{**i, "name": i["path"] if n.lower() in twice else n} for i, n in zip(items, last)]


def _counted(names: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for n in names:
        out[n] = out.get(n, 0) + 1
    return out


def find_named(text: str, items: list[Item]) -> list[tuple[int, str, str, Item]]:
    """Where names stand in a text: place, letters, kind and what it is. The longest one counts, so `plan.md` is not `plan`."""
    out = []
    for m in KIND.finditer(text):
        best = max(
            (
                i
                for i in items
                if text.startswith(i["name"], m.end()) and not re.match(r"[\w-]", text[m.end() + len(i["name"]) :])
            ),
            key=lambda i: len(i["name"]),
            default=None,
        )
        if best:
            out.append((m.start(), m[0] + best["name"], KINDS[m[1].lower()], best))
    return out


def show(text: str, items: list[Item]) -> str:
    names = {i["id"]: i["name"] for i in items}
    return ID.sub(lambda m: f"#{m[1]}:{names[m[2]]}" if m[2] in names else m[0], text)


def hide(text: str, items: list[Item]) -> str:
    for at, said, kind, item in reversed(find_named(text, items)):
        text = f"{text[:at]}#{kind}:{item['id']}{text[at + len(said) :]}"
    return text


def made_in(path: list[Message]) -> list[dict[str, Any]]:
    """Each picture of the chat with the id it has alone, oldest first. One that is not finished yet has only the id of its run."""
    out = []
    for m in path:
        if m["role"] == "user":
            out += [
                {"tag": p["tag"], "label": p.get("name") or "Attached picture", "message": m["id"], "extra": p["tag"]}
                for p in m["parts"]
                if p.get("type") == "image" and str(p.get("tag") or "").startswith("img:")
            ]
        for e in m.get("extras") or []:
            if not e.get("tag") or not (e["images"] or e["status"] == "running"):
                continue
            alone = re.match(r"(img|lib|kb):", e["tag"])
            tags = [
                e["tag"] if alone else f"{e['tag']}.{n}" for n in (e.get("numbers") or range(1, len(e["images"]) + 1))
            ] or [e["tag"]]
            out += [
                {
                    "tag": t,
                    "label": e["label"],
                    "message": m["id"],
                    "extra": e["id"],
                    "unfinished": bool(e.get("partial")) or e["status"] == "running",
                }
                for t in tags
            ]
    return out


def prefixes(made: list[dict[str, Any]], items: list[Item]) -> list[tuple[str, str, str]]:
    """What can stand after a `#`, and what each names. Only those with something in them."""
    kinds = list(dict.fromkeys(m["tag"].partition(":")[0] for m in made))
    return [
        *([("img:", "Pictures you attached", "")] if "img" in kinds else []),
        *((f"{k}:", f"Pictures made with {k.capitalize()}", "") for k in kinds if k != "img" and k not in KINDS),
        *([("lib:", "Files of the Library", "")] if items else []),
        *([("kb:", "Knowledge Bases and what is in them", "")] if any(i["base"] for i in items) else []),
    ]


def fitting(word: str, made: list[dict[str, Any]], items: list[Item]) -> list[tuple[str, str, str]]:
    """What fits to the letters after a `#`: what is written, its name, and a word about it. Pictures first, the newest on top.
    After a `#` alone these are the prefixes."""
    if not word:
        return prefixes(made, items)
    wanted = word.lower()
    prefix, colon, rest = wanted.partition(":")
    if not colon:
        prefix, rest = "", wanted
    prefix = "img" if prefix == "image" else prefix

    def fits(m: dict[str, Any]) -> bool:
        kind, _, name = m["tag"].partition(":")
        if prefix:
            return kind == prefix and name != rest and (rest in name or rest in m["label"].lower())
        return not rest or f"{kind}{name}".startswith(rest) or rest in name or rest in m["label"].lower()

    out = [
        (m["tag"], one_line(m["label"], 80), "Not finished" if m.get("unfinished") else "In this chat")
        for m in reversed(made)
        if prefix not in KINDS and fits(m)
    ][: 12 if prefix else 8]
    # "#12" is a number far more often than a file.
    if prefix and prefix not in KINDS or not prefix and rest.isdecimal():
        return out

    def right(i: Item) -> bool:
        path = i["path"].lower()
        kind = not prefix and rest and ("lib".startswith(rest) or i["base"] and "kb".startswith(rest))
        return (
            (KINDS.get(prefix) != "kb" or i["base"])
            and (not rest or rest in path or kind)
            and i["name"].lower() != rest
        )

    found = sorted(
        (i for i in items if right(i)), key=lambda i: (not i["name"].lower().startswith(rest), -i["updated_at"])
    )
    for i in found[: 12 - len(out)]:
        what = (
            ("Knowledge Base" if i["kind"] == "folder" else "In a Knowledge Base")
            if i["base"]
            else "Folder"
            if i["kind"] == "folder"
            else "Library"
        )
        out.append((f"{KINDS.get(prefix) or ('kb' if i['base'] else 'lib')}:{i['name']}", clean(i["path"]), what))
    return out
