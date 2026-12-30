"""How long a model thinks before it answers: the levels it has, and which one a request asks for (`reasoning_effort`).

Only some model servers tell the levels. For the others an administrator writes them down (`efforts` in `model_rules`), and that also counts
over what a server tells. A model without levels is asked for nothing, so all is as the model server does it.
"""

from __future__ import annotations

import re
from typing import Any

NONE, USUAL = "none", "high"
LEVEL = re.compile(r"[a-z0-9_-]{1,20}")
MOST = 12


def tidy(levels: Any) -> list[str]:
    """Those that can be levels, each once, in the order they came."""
    if not isinstance(levels, list):
        return []
    found = [text for v in levels if isinstance(v, str) and LEVEL.fullmatch(text := v.strip().lower())]
    return list(dict.fromkeys(found))[:MOST]


def told(entry: dict[str, Any]) -> list[str]:
    """What an entry of the standard model list says, the way models.dev writes it down:
    [{"type": "effort", "values": ["none", "low", "high"]}], or {"type": "toggle"} for a model that only thinks or does not."""
    options, reasoning = entry.get("reasoning_options"), entry.get("reasoning")
    options = [o for o in options if isinstance(o, dict)] if isinstance(options, list) else []
    levels = tidy(
        [v for o in options if o.get("type") == "effort" and isinstance(o.get("values"), list) for v in o["values"]]
    )
    can_stop = any(o.get("type") == "toggle" for o in options) or (
        not levels and isinstance(reasoning, dict) and reasoning.get("can_disable") is True
    )
    return levels if NONE in levels or not can_stop else [NONE, *levels]


def chosen(model: dict[str, Any], wanted: str) -> str:
    """The level for a request. What this model does not have counts as not chosen, and "" leaves it to the model server."""
    levels = model.get("efforts") or []
    return wanted if wanted in levels else USUAL if USUAL in levels else ""
