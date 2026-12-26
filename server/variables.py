"""`{{date}}` and the like in a system prompt.

The start of a prompt must not change by itself, or the model reads the whole chat again. So every value belongs to the
chat: the day it was started stays its day, also when it goes on a week later. The time of now comes with the messages.
"""

from __future__ import annotations

import platform
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

PLACE = re.compile(r"\{\{\s*(\w+)\s*\}\}")

# Name, what the user reads about it, and its value for a chat that started then with this model.
ALL: list[tuple[str, str, Callable[[datetime, str], str]]] = [
    ("date", "The day the chat was started", lambda at, model: f"{at.day} {at:%B %Y}"),
    ("weekday", "The day of the week it was started", lambda at, model: f"{at:%A}"),
    ("time", "The time it was started", lambda at, model: f"{at:%H:%M}"),
    ("year", "The year it was started", lambda at, model: str(at.year)),
    ("model", "The model that replies", lambda at, model: model),
    ("system", "The system of this computer", lambda at, model: f"{platform.system()} {platform.release()}".strip()),
]


def _started(chat: dict[str, Any] | None) -> datetime:
    at = (chat or {}).get("created_at")
    return datetime.fromtimestamp(at / 1000) if at else datetime.now()


def fill(text: str, chat: dict[str, Any], model: str) -> str:
    """A name that is not known stays as it was written: it may be meant for something else."""
    if "{{" not in text:
        return text
    at, known = _started(chat), {name: value for name, _, value in ALL}
    return PLACE.sub(lambda m: known[m[1].lower()](at, model) if m[1].lower() in known else m[0], text)


def listed(chat: dict[str, Any] | None, model: str) -> list[dict[str, str]]:
    at = _started(chat)
    return [{"name": name, "about": about, "value": value(at, model)} for name, about, value in ALL]
