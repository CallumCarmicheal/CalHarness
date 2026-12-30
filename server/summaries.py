"""What to ask for a short summary of the model's thinking, and of a whole stretch of work.

Only thoughts, tool names and arguments are read, never tool results: those are untrusted, can be huge, and
the thoughts after them already say what mattered.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .context import CHARS_PER_TOKEN

SECTIONS = 12  # Thoughts per reply. The rest keep showing how they start.
MESSAGES = 3  # Replies looked at after each new one, for those that were interrupted.

SYSTEM = "You write short notes about the work of an AI assistant for the person it works for. Reply with the note only: no heading, no quotes, no lists, no code."
THOUGHT = (
    "Below is what the assistant was thinking. Sum it up in one or two short sentences, at most 40 words, as the assistant "
    '("I\'m checking…", "I need to…"). Say what it worked out or decided and why, not that it was thinking. '
    "Write <<in the language of the user's request>>."
)
WORK = (
    "Below are the steps the assistant took, in order. Say in one phrase of at most 12 words what it got done, starting with a "
    'past tense verb, like "Listed the user\'s folders and showed the recent images". If it failed, say so. '
    "Write <<in the language of the user's request>>. No full stop."
)


def runs(parts: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """Stretches of thinking and tool calls without text in between, as (first, end)."""
    out, start = [], None
    for i, part in enumerate([*parts, {"type": "text"}]):
        step = part["type"] in ("reasoning", "tool")
        if step and start is None:
            start = i
        elif not step and start is not None:
            out.append((start, i))
            start = None
    return out


def missing(message: dict[str, Any], least: int) -> bool:
    """Whether something of this reply was not summed up yet."""
    parts = message["parts"]
    return (
        message["role"] == "assistant"
        and message["status"] != "streaming"
        and (
            any(p["type"] == "reasoning" and not p.get("summary") and len(p["text"].strip()) > least for p in parts)
            or any(is_work(parts[a:b]) and (parts[a].get("worked") or {}).get("steps") != b - a for a, b in runs(parts))
        )
    )


def is_work(steps: list[dict[str, Any]]) -> bool:
    """Whether the page shows these on one "Worked" line."""
    return len(steps) > 1 and any(p["type"] == "tool" for p in steps)


def shorten(text: str, tokens: int) -> str:
    """Most of the start, and the end, where thoughts tend to reach their conclusion."""
    limit = int(tokens * CHARS_PER_TOKEN)
    if len(text) <= limit:
        return text
    tail = limit // 4
    return f"{text[: limit - tail]}\n[…]\n{text[-tail:]}"


def _ask(task: str, question: str, body: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"{task}\n\n<request>\n{question[:600]}\n</request>\n\n<work>\n{body}\n</work>"},
    ]


def ask_thought(question: str, text: str, tokens: int) -> list[dict[str, str]]:
    return _ask(THOUGHT, question, shorten(text, tokens))


def ask_work(question: str, steps: list[dict[str, Any]], tokens: int) -> list[dict[str, str]]:
    lines = []
    for p in steps:
        if p["type"] == "reasoning":
            lines.append(f"- Thought: {' '.join((p.get('summary') or p['text']).split())[:400]}")
        else:
            args = json.dumps(p.get("input") or p.get("args") or {}, ensure_ascii=False)[:200]
            lines.append(f"- Used {p.get('tool') or p['name']} {args} ({p['status']})")
    return _ask(WORK, question, shorten("\n".join(lines), tokens))


def clean(text: str, limit: int) -> str | None:
    text = re.sub(r"</?(?:work|request)>", "", text)
    text = " ".join(
        re.sub(r"^\s*(?:[#>*-]+\s+|\*{0,2}(?:summary|note)\*{0,2}\s*:\s*\*{0,2})", "", text, flags=re.I).split()
    )
    if len(text) > 1 and text[0] in "\"“'" and text[-1] in "\"”'":
        text = text[1:-1].strip()
    if not text or text.startswith("```"):
        return None
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"
