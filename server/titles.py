"""Names a chat after its first reply. `ASK` goes at the end of the chat, `ask_about` is a request of its own; background.py picks."""

from __future__ import annotations

import re
from typing import Any

from . import tags

ASK = (
    "Write a title for this chat so far: 2 to 6 words, <<in the language the user writes in>>, specific, no quotes, no emoji. "
    "Do not use tools or blocks. Answer right away without thinking it over, with the title only."
)
ABOUT = (
    "Below are parts of a chat between a user and an assistant. Write a title for it: 2 to 6 words, <<in the language the user writes in>>, "
    "specific, no quotes, no emoji. Reply with the title only."
)
PIECE = 2400  # Characters of each message.
LATEST = 6  # Messages. A chat that is longer already has a name the user knows.


def clean(text: str) -> str | None:
    """The title in the answer, or None if the model wrote something else."""
    line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    line = re.sub(r"^(?:#+\s*|[*_]{1,2}|title\s*:\s*)+", "", line, flags=re.I)
    line = " ".join(line.strip(" \t\"'“”‘’«»「」*_`").split()).rstrip(".")
    if not line or len(line) > 80 or line.startswith("root =") or text.lstrip().startswith("```"):
        return None
    return line


def said(message: dict[str, Any] | None) -> str:
    text = "\n".join(p["text"] for p in (message or {}).get("parts", []) if p["type"] == "text").strip()
    text = tags.readable(text, tags.titles([message])) if message else text
    return text if len(text) <= PIECE else f"{text[:PIECE]} […]"


def ask_about(path: list[dict[str, Any]], avoid: list[str]) -> list[dict[str, str]]:
    """How the chat began and where it is now. Used when the user asks for a new title, perhaps long after the chat left the cache."""
    asked, answered = ([m for m in path if m["role"] == role] for role in ("user", "assistant"))
    pieces = [
        ("First message", asked[:1]),
        ("First reply", answered[:1]),
        ("Latest message", asked[1:][-1:]),
        ("Latest reply", answered[1:][-1:]),
    ]
    body = "\n\n".join(f"## {name}\n\n{text}" for name, found in pieces if found and (text := said(found[0])))
    if avoid:
        body += "\n\nThe user did not like these titles, so write a different one: " + "; ".join(avoid)
    return [{"role": "system", "content": ABOUT}, {"role": "user", "content": body}]
