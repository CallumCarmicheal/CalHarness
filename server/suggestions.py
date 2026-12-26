"""What the user could say next, asked like the title in titles.py: at the end of the chat or on its own."""

from __future__ import annotations

import re
from typing import Any

from .titles import said

MOST = 4
TASK = (
    "Suggest 3 or 4 short messages the user could send next in this chat: follow-up questions or requests that lead somewhere new, "
    "at most 12 words each, written as the user, in the language the user writes in. "
    "One message per line, with nothing else."
)
ASK = f"{TASK} Do not use tools or blocks. Answer right away without thinking it over."
LATEST = 4  # Messages, when the chat itself is not sent.


def ask_about(path: list[dict[str, Any]]) -> list[dict[str, str]]:
    body = "\n\n".join(f"## {'User' if m['role'] == 'user' else 'Assistant'}\n\n{text}" for m in path[-LATEST:] if (text := said(m)))
    return [{"role": "system", "content": f"Below is the end of a chat between a user and an assistant. {TASK}"}, {"role": "user", "content": body}]


def wanted(message: dict[str, Any]) -> bool:
    """A visual reply can bring its own follow-ups."""
    text = "".join(p["text"] for p in message["parts"] if p["type"] == "text")
    return message["status"] == "done" and bool(text.strip()) and "FollowUpBlock(" not in text


def clean(text: str) -> list[str]:
    if "```" in text or "root =" in text:
        return []
    found: list[str] = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:[-*•–]|\d+[.)])\s*", "", line).strip().strip("\"“”*").strip()
        # A line that ends in a colon introduces the list.
        if line and len(line) <= 140 and not line.endswith(":") and line.lower() not in (f.lower() for f in found):
            found.append(line)
    return found[:MOST]
