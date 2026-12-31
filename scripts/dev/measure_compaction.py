"""What is still known of a made-up chat after it was compacted several times, with a real model. In a folder of its own that is thrown away.

python scripts/dev/measure_compaction.py ADDRESS MODEL [context]
"""

from __future__ import annotations

import json
import socket
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import store
from server.app import create_app
from server.config import Config
from tests.conftest import Client, Served

CONTEXT = int(sys.argv[3]) if len(sys.argv) > 3 else 14_000
FILL = (
    "That fits the rest of the plan, because the old mill stands close to the river and the road to it is only wide enough for one cart. "
    "The carpenters work from the north side, the roof comes last, and what is left over is kept dry in the shed until the weather is better. "
) * 4
ROUNDS = 8
ROOMS = "attic bakery cellar dairy entry forge gallery hall icehouse kitchen library mill nursery office pantry quarters".split()
COLOURS = "amber beige coral denim ebony fawn ginger hazel ivory jade khaki lilac maroon navy olive pearl".split()
NEVER = "tiles curtains mirrors carpets shelves candles plants clocks posters benches lamps rugs vases stools screens hooks".split()
# (who says it, the sentence, what has to be found of it later). One list for each time the chat is compacted.
TALK = [
    [
        said
        for i in (2 * turn, 2 * turn + 1)
        for said in (
            ("user", f"In the {ROOMS[i]} I want {COLOURS[i]} walls.", [COLOURS[i]]),
            (
                "assistant",
                f"The door of the {ROOMS[i]} has the order number D-{4127 + 311 * i}.",
                [f"D-{4127 + 311 * i}"],
            ),
            ("user", f"Never put {NEVER[i]} into the {ROOMS[i]}.", [NEVER[i]]),
            ("assistant", f"The floor of the {ROOMS[i]} costs {1234 + 577 * i} euros.", [str(1234 + 577 * i)]),
        )
    ]
    for turn in range(ROUNDS)
]
AFTER = ["How is the weather for roofing in general?", "What tools does a roofer carry?"]


def add(folder: Path, chat: str, said: list[tuple[str, str, list[str]]], model: str) -> None:
    c = sqlite3.connect(folder / "chat.db", timeout=20, isolation_level=None)
    c.row_factory = sqlite3.Row
    if True:
        for who, text, _ in said:
            asked = text if who == "user" else "Go on with the next part, please."
            reply = f"{text} {FILL}" if who == "assistant" else f"Noted. {FILL}"
            for role, words in (("user", asked), ("assistant", reply)):
                parent = store.get_chat(c, chat)["active_leaf_id"]
                store.add_message(
                    c,
                    chat,
                    parent,
                    role,
                    [{"type": "text", "text": words}],
                    model=model if role == "assistant" else None,
                )
    c.close()


def one(address: str, model: str) -> None:
    folder = Path(tempfile.mkdtemp(prefix="calharness-measure-"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(Config(data_dir=folder, port=port, lm_home=folder / "lm"))
    served, c = Served(app, port), Client(port)
    c.enter(app.state.api.users.code)
    c.call(
        "PATCH", "/api/admin/settings", {"lmstudio_url": address, "model_rules": {model: {"context_length": CONTEXT}}}
    )
    c.call(
        "PATCH",
        "/api/settings",
        {"ui_mode": "off", "suggestions": False, "smart_titles": False, "recaps": False, "compact": False},
    )
    chat = c.new_chat(model)
    known: list[tuple[int, str, str]] = []
    for turn, said in enumerate(TALK, 1):
        add(folder, chat, [*said, *(("user", text, []) for text in AFTER)], model)
        known += [(turn, who, word) for who, _, words in said for word in words]
        started, had = time.monotonic(), sum(bool(m["compact"]) for m in c.state(chat)["messages"])
        c.call("POST", f"/api/chats/{chat}/compact")
        while sum(bool(m["compact"]) for m in c.state(chat)["messages"]) == had and time.monotonic() - started < 90:
            time.sleep(0.2)
        given = json.dumps(c.call("GET", f"/api/chats/{chat}/context")["messages"], ensure_ascii=False)
        given = given.lower().replace(",", "")  # 1,234 is as good as 1234.
        lost = [f"{word} ({who} {at})" for at, who, word in known if word.lower() not in given]
        notes = [m["compact"] for m in c.state(chat)["messages"] if m["compact"]][-1]
        print(
            f"compaction {turn}: {len(known) - len(lost)} of {len(known)} known, {notes['before']} -> {notes['after']} tokens, "
            f"{time.monotonic() - started:.0f} s, notes {len(notes['text'])} letters. Lost: {', '.join(lost) or 'nothing'}"
        )
    served.stop()


if __name__ == "__main__":
    one(sys.argv[1], sys.argv[2])
