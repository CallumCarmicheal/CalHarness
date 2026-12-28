"""Finding the cards of plugins in the text of a reply, and what stands there in place of their code."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, unquote

from .chat import Message

# As in server/plugins.py: which block it is comes as a number.
MARK = "\ue000"  # Stands around the id of a card. No letter of any language.
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*([^\s`]*)[^`\n]*\n(.*?)^ {0,3}\1[`~]*[ \t]*$", re.M | re.S)


def wanted(message: Message, labels: set[str]) -> bool:
    """Whether a reply can have cards."""
    if message["role"] != "assistant" or message["status"] == "streaming" or not labels:
        return False
    return any(
        str(((p.get("data") or {}).get("show") or {}).get("label")).lower() in labels
        if p.get("type") == "tool"
        else p.get("type") == "text" and any(m[2].lower() in labels for m in FENCE.finditer(p["text"]))
        for p in message["parts"]
    )


def with_cards(text: str, part: int, cards: list[dict[str, Any]]) -> str:
    """The text of a reply with a mark in place of each card's code, for `at_cards`."""
    mine, count = {c["block"]: c for c in cards if c["part"] == part}, -1

    def mark(m: re.Match[str]) -> str:
        nonlocal count
        count += 1
        card = mine.get(count)
        return f"\n{MARK}{quote(card['id'], safe='')}{MARK}\n" if card else m[0]

    # What the model wrote itself is no mark.
    return FENCE.sub(mark, text.replace(MARK, "")) if mine else text


def at_cards(text: str) -> list[tuple[str, str]]:
    """The pieces of such a text: ("text", words) and ("card", its id)."""
    out = [("card", unquote(piece)) if n % 2 else ("text", piece) for n, piece in enumerate(text.split(MARK))]
    return [(kind, piece) for kind, piece in out if piece.strip()]
