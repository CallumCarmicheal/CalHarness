"""Names a chat after its first reply.

The request is the chat itself with one question added. The model has just read all of that, so only the
question is new to it. A separate request with the texts pasted in would be read from the start, and could
push the chat out of LM Studio's cache.
"""

from __future__ import annotations

import re

ASK = (
    "Write a title for this chat so far: 2 to 6 words, in the language the user writes in, specific, no quotes, no emoji. "
    "Do not use tools or blocks. Reply with the title only."
)
LATEST = 6  # Messages. A chat that is longer already has a name the user knows.


def clean(text: str) -> str | None:
    """The title in the answer, or None if the model wrote something else."""
    line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    line = re.sub(r"^(?:#+\s*|[*_]{1,2}|title\s*:\s*)+", "", line, flags=re.I)
    line = " ".join(line.strip(" \t\"'“”‘’«»「」*_`").split()).rstrip(".")
    if not line or len(line) > 80 or line.startswith("root =") or text.lstrip().startswith("```"):
        return None
    return line
