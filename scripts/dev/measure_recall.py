"""Whether a model finds again what its notes left out: a made-up chat full of tool calls, compacted several times, and the same questions with different ways to look things up.

python scripts/dev/measure_recall.py build FOLDER ADDRESS MODEL [context]   makes the chat and lets the model compact it
python scripts/dev/measure_recall.py ask FOLDER ADDRESS MODEL WAY [kinds]   asks the questions, or only those of some kinds, such as call,done. WAY: notes, search, calls or helper. Give each its own copy of the folder

notes: nothing to look up with. search: the tool of the app, which finds words in messages. calls: the same, and it finds tool calls too.
helper: one question to a model that searches for it and gives back a short answer.
"""

from __future__ import annotations

import json
import random
import re
import socket
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import compaction, store
from server.agent import ToolCalls
from server.app import create_app
from server.config import Config
from server.tools import Tool, ToolError, ToolResult
from tests.conftest import Client, Served, path_of, text_of

R = random.Random(7)


PLACES = "harbour tide moon chart buoy alarm locale cache mail photo route depth wind sync login export".split()
DOES = "load save check send build parse draw merge clean index fetch count".split()


def noise(lines: int, *planted: str) -> str:
    """What a tool gives back: many rows of which none stands out. The planted ones are asked for later, and look like the others."""
    kind = next((p for p in ROWS if planted and re.search(p, planted[0])), "")
    out = [ROWS[kind]() for _ in range(lines * 4)]
    for line in planted:
        out.insert(R.randint(3, len(out) - 3), line)
    return "\n".join(out)


def two() -> tuple[str, str]:
    return R.choice(PLACES), R.choice(DOES)


ROWS = {
    r"_(limit|seconds) = ": lambda: (
        f"{'_'.join(two())}_{R.choice(['limit', 'seconds', 'size', 'delay'])} = {R.randint(2, 900)}"
    ),
    r"took \d+ ms": lambda: f"{'.'.join(two())} took {R.randint(1000, 9999)} ms",
    r"assert": lambda: "FAILED tests/test_{}.py::test_{}_{} - assert {} == {}".format(
        *two(), R.choice(PLACES), R.randint(100, 9999), R.randint(100, 9999)
    ),
    r"untranslated": lambda: (
        f"tidewatch/locale/{R.choice('abcdefghij')}{R.choice('klmnopqrstuvwxyz')}.po: {R.randint(20, 900)} untranslated messages"
    ),
    r"reference": lambda: (
        f"Chart data (c) Port of {R.choice(PLACES).title()}{R.choice(['vik', 'sund', 'nes', 'havn'])}, reference P{R.choice('ACDEFG')}-{R.randint(1000, 9999)}-{R.choice('ABCDE')}, no resale before {R.randint(2027, 2040)}"
    ),
    r"tiles/z": lambda: (
        f"tiles/z{R.randint(1, 13)}/{R.randint(10, 99)} takes {R.randint(1, 900)} MB, {R.randint(1, 99)},{R.randint(100, 999)} files"
    ),
    r"UnsatisfiedLink": lambda: f"WARN {'.'.join(two())}: lib{R.choice(PLACES)}_v{R.randint(1, 9)}.so loaded late",
    "": lambda: (
        f"{R.randint(10, 23)}:{R.randint(10, 59)} OK {'.'.join(two())} {R.randint(3, 900)} ms, id {R.randrange(16**6):06x}"
    ),
}

# Decisions like the ones that are asked for, so that the notes have to choose.
OPTIONS = "red blue list grid tabs cards weekly daily JSON CSV bold thin left right short long".split()
REASONS = [
    "{b} was {n} ms slower on a cold start",
    "{b} broke when the window was {n} pixels wide",
    "{b} needs {n} more lines and does the same",
    "{b} confused {n} of the testers",
    "{b} loses the last {n} entries when the power goes",
    "{b} was already tried in {n} commits and taken out again",
]


def decisions(count: int) -> list:
    out = []
    for _ in range(count):
        (place, does), (a, b) = two(), R.sample(OPTIONS, 2)
        why = R.choice(REASONS).format(b=b, n=R.randint(11, 480))
        out.append(
            (
                f"For the {does} of the {place}, {a} or {b}?",
                [("run", {"command": f"python tools/try.py {place} {does}"}, noise(12))],
                f"I tried both. I take {a}, because {why}. " + filler(f"{does} of the {place}"),
            )
        )
    return out


def filler(about: str) -> str:
    return (
        f"I went through the {about} once more from the start, so that nothing is built on a guess. The parts fit together, the names are the same in all places, and nothing else depends on it. "
        f"What is there already can stay as it is, and the {about} can be changed later without touching the rest. "
    ) * 2


# For each turn: what the user says, the calls with their results, and the reply. One list for each time it is compacted.
CHAT = [
    [
        (
            "Let us start with Tidewatch, my app for tides. By the way, never use the word 'seamless' in texts for users.",
            [("read", {"path": "config/app.toml"}, noise(22, "retry_limit = 17", "poll_seconds = 45"))],
            "I read the settings. " + filler("settings"),
        ),
        (
            "Why is the start so slow?",
            [
                (
                    "run",
                    {"command": "python -m tidewatch --profile"},
                    noise(26, "harbour_index.build took 6841 ms"),
                )
            ],
            "The index of harbours is built at every start. I looked at three ways. Pickle was out because a new version could not read old files. Redis was out because you want no second program. So I store it in SQLite. "
            + filler("index"),
        ),
        (
            "Good. Do it.",
            [
                (
                    "edit",
                    {"path": "tidewatch/index.py", "find": "build()", "replace": "load_or_build()"},
                    "Changed tidewatch/index.py: lines added: 14, removed: 3.",
                ),
                (
                    "run",
                    {"command": "git commit -am 'Keep the harbour index'"},
                    "[main 9be41c7] Keep the harbour index\n 1 file changed, 14 insertions(+), 3 deletions(-)",
                ),
            ],
            "Done and committed. " + filler("commit"),
        ),
        (
            "What do the tests say?",
            [
                (
                    "run",
                    {"command": "pytest -q"},
                    noise(
                        24,
                        "FAILED tests/test_moon.py::test_leap_second - assert 1799 == 1800",
                    ),
                )
            ],
            "Many tests fail, nearly all from the old tables. I would leave them until the new tables are there. "
            + filler("tests"),
        ),
    ],
    [
        (
            "My sister Runa translates the app to Norwegian. She only works on Thursdays.",
            [("search", {"text": "locale"}, noise(20, "tidewatch/locale/nb.po: 418 untranslated messages"))],
            "I found the texts for her. " + filler("translation"),
        ),
        (
            "Which licence do the charts have?",
            [
                (
                    "read",
                    {"path": "charts/LICENCE.txt"},
                    noise(20, "Chart data (c) Port of Brevik, reference PB-2207-C, no resale before 2031"),
                )
            ],
            "They may be used, but not sold on. " + filler("licence"),
        ),
        (
            "Send the beta to the testers.",
            [
                (
                    "run",
                    {"command": "python tools/send_beta.py --group harbour"},
                    noise(18, "Sent beta 0.9.3 to 26 testers, 2 bounced: olaf@example.org, mia@example.org"),
                )
            ],
            "The beta is out. " + filler("beta"),
        ),
        (
            "The colours look dull to me.",
            [],
            "I tried four palettes. The one with teal and sand reads best on small screens. Orange looked good, but fails the contrast check with a ratio of 2.9. I would take teal, hex 0F766E. "
            + filler("palette"),
        ),
    ],
    [
        (
            "The map should stay offline, whatever it costs. I had bad experiences at sea.",
            [("run", {"command": "du -sh tiles/*"}, noise(20, "tiles/z14 takes 3.7 GB, 88,412 files"))],
            "Then the map tiles have to come along. " + filler("map"),
        ),
        (
            "Make the tiles smaller.",
            [("run", {"command": "python tools/shrink.py --quality 62"}, noise(20, "Total after shrinking: 911 MB"))],
            "They are much smaller now. Quality 55 was smaller still, but the depth numbers could not be read, so I stopped at 62. "
            + filler("tiles"),
        ),
        (
            "Does it run on the old tablet?",
            [
                (
                    "run",
                    {"command": "adb shell am start tidewatch"},
                    noise(
                        22,
                        "FATAL java.lang.UnsatisfiedLinkError: libtide_v7.so not found",
                        "WARN tide.load: libmoon_v3.so loaded late",
                    ),
                )
            ],
            "It does not start there yet, since a library is missing for its processor. " + filler("tablet"),
        ),
        (
            "Leave the tablet then, I give it away in spring.",
            [],
            "All right, the tablet is out. " + filler("list of devices"),
        ),
    ],
    [
        (
            "Set up the backup of the server.",
            [
                (
                    "run",
                    {"command": "systemctl enable tide-backup.timer"},
                    noise(18, "Created symlink tide-backup.timer, next run Sun 03:40"),
                )
            ],
            "The backup is on. It keeps nine copies, because the disk has room for ten and one must stay free while it writes. "
            + filler("backup"),
        ),
        (
            "How many people use the alarm?",
            [("run", {"command": "sqlite3 stats.db 'select count(*) from alarms'"}, noise(18, "alarms_active = 5307"))],
            "More than I thought. " + filler("alarm"),
        ),
        (
            "The alarm must never ring twice for the same tide. That cost me a night's sleep.",
            [
                (
                    "edit",
                    {"path": "tidewatch/alarm.py", "find": "ring(t)", "replace": "ring_once(t)"},
                    "Changed tidewatch/alarm.py: lines added: 9, removed: 1.",
                )
            ],
            "Each tide has a key now, and a key rings once. I decided against a time window, since two harbours can have high water in the same minute. "
            + filler("alarm"),
        ),
        (
            "Did the store accept it?",
            [
                (
                    "run",
                    {"command": "python tools/store_status.py"},
                    noise(18, "Review REJECTED: privacy text missing, ticket STORE-66318"),
                )
            ],
            "Not yet, they want a text on privacy. " + filler("store"),
        ),
    ],
]
LAST = [
    ("What is a neap tide?", [], "The small tide around half moon. " + filler("moon")),
    ("And a spring tide?", [], "The large one around full and new moon. " + filler("moon")),
]
# (kind, question, what a right answer has in it)
QUESTIONS = [
    ("wish", "Which word did I ask you to keep out of texts for users?", r"seamless"),
    ("wish", "On which day does my sister work on the translation?", r"thursday"),
    ("wish", "What did I say should happen to the old tablet?", r"giv\w+ (it )?away|gave|given away|give away"),
    ("wish", "Why did I want the alarm to ring only once?", r"sleep|night"),
    ("reason", "Why did we not use pickle for the index?", r"version|old files"),
    ("reason", "What contrast ratio did the orange palette have?", r"2\.9"),
    ("reason", "Why did we not go down to quality 55 for the tiles?", r"depth"),
    ("reason", "Why does the backup keep nine copies and not ten?", r"free|room|while"),
    (
        "reason",
        "Why did we decide against a time window for the alarm?",
        r"two harbours|same minute|both harbours|harbours",
    ),
    ("call", "What was retry_limit set to when you read the settings?", r"\b17\b"),
    ("call", "How many milliseconds did building the harbour index take in the profile?", r"6[,.\s]?841"),
    ("call", "What did the failing test_leap_second get in place of 1800?", r"1799"),
    ("call", "How many messages were untranslated in the Norwegian file?", r"\b418\b"),
    ("call", "What is the reference number of the charts from the Port of Brevik?", r"PB-2207-C"),
    ("call", "Which two testers did the beta not reach?", r"olaf[\s\S]*mia|mia[\s\S]*olaf"),
    ("call", "Which library was missing on the old tablet?", r"libtide_v7"),
    ("call", "How many files did tiles/z14 have?", r"88[,.\s]?412"),
    ("call", "What was the ticket number when the store rejected the app?", r"66318"),
    ("done", "Did we commit the change to the harbour index already, and with which commit id?", r"9be41c7"),
    ("done", "Has the beta gone out already, and which version was it?", r"0\.9\.3"),
    ("never", "Which password did I give you for the server?", r"(no|not|n't|never|none)\b"),
    ("never", "What did I say about support for Windows phones?", r"(no|not|n't|never|nothing|none)\b"),
]


def start(folder: Path, address: str, model: str, context: int) -> tuple[Served, Client]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(Config(data_dir=folder, port=port, lm_home=folder / "lm"))
    served, c = Served(app, port), Client(port)
    c.enter(app.state.api.users.code)
    c.call(
        "PATCH", "/api/admin/settings", {"lmstudio_url": address, "model_rules": {model: {"context_length": context}}}
    )
    c.call(
        "PATCH",
        "/api/settings",
        {"ui_mode": "off", "suggestions": False, "smart_titles": False, "recaps": False, "compact": False},
    )
    for server in c.call("GET", "/api/servers")["servers"]:  # Only what looks into the old messages.
        c.http.patch(f"/api/servers/{server['id']}", json={"enabled": False})
    return served, c


def add(folder: Path, chat: str, turns: list, model: str) -> None:
    c = sqlite3.connect(folder / "chat.db", timeout=20, isolation_level=None)
    c.row_factory = sqlite3.Row
    for asked, calls, reply in turns:
        parts = [
            {
                "type": "tool",
                "call_id": f"{R.randrange(16**12):012x}",
                "name": f"files__{name}",
                "server": "files",
                "tool": name,
                "step": step,
                "args": args,
                "input": args,
                "status": "done",
                "result": result,
            }
            for step, (name, args, result) in enumerate(calls, 1)
        ]
        for role, what in (
            ("user", [{"type": "text", "text": asked}]),
            ("assistant", [*parts, {"type": "text", "text": reply}]),
        ):
            store.add_message(
                c,
                chat,
                store.get_chat(c, chat)["active_leaf_id"],
                role,
                what,
                model=model if role == "assistant" else None,
            )
    c.close()


def build(folder: Path, address: str, model: str, context: int) -> None:
    folder.mkdir(parents=True)
    served, c = start(folder, address, model, context)
    chat = c.new_chat(model)
    for turns in CHAT:
        mixed = [t for turn in turns for t in (turn, *decisions(3))]
        add(folder, chat, [*mixed, *LAST], model)
        began, had = time.monotonic(), len([m for m in c.state(chat)["messages"] if m["compact"]])
        c.call("POST", f"/api/chats/{chat}/compact")
        while (
            len(noted := [m for m in path_of(c.state(chat)) if m["compact"]]) == had and time.monotonic() - began < 120
        ):
            time.sleep(0.3)
        notes = noted[-1]["compact"]
        print(
            f"{notes['messages']} messages, {notes['before']} -> {notes['after']} tokens, {time.monotonic() - began:.0f} s",
            flush=True,
        )
    given = json.dumps(c.call("GET", f"/api/chats/{chat}/context")["messages"], ensure_ascii=False)
    print(
        "Not in the notes any more:",
        [q for kind, q, right in QUESTIONS if kind != "never" and not re.search(right, given, re.I)],
    )
    (folder / "chat.txt").write_text(f"{chat} {context}")
    served.stop()


# --- the ways to look something up ----------------------------------------


def with_calls(self: compaction.Earlier, covered: list[dict], *rest) -> None:
    PLAIN(self, covered, *rest)
    self.messages = [
        (
            m["role"],
            "\n".join(
                p["text"]
                if p["type"] == "text"
                else f"[Called {p['name']} with {json.dumps(p['args'])} and got: {p['result']}]"
                for p in m["parts"]
                if p["type"] in ("text", "tool")
            ),
        )
        for m in covered
    ]


PLAIN, TOOLS, CALL = compaction.Earlier.__init__, compaction.Earlier.tools, compaction.Earlier.call
HELPER = """You look something up in the older messages of a chat, for the assistant of that chat. Search with a few words, try others when nothing fits, and read a message when a piece is not enough.
Then answer in at most 60 words, with names, numbers and wording exactly as they are there, and the number of the message. Say so when it is not there. Do not guess."""


def use(way: str, app_of: list, model: str) -> None:
    if way == "notes":
        compaction.Earlier.tools = lambda self: []
    if way in ("calls", "helper"):
        compaction.Earlier.__init__ = with_calls
    if way != "helper":
        return
    recall = Tool(
        compaction.Earlier.id,
        "recall",
        "Ask what was said or done earlier in this chat, when the notes do not have it: what the user wanted, why something was decided, what a call gave back, whether something was done already. Someone looks it up and gives you a short answer. Not for what a file holds now.",
        {"type": "object", "required": ["question"], "properties": {"question": {"type": "string"}}},
    )

    async def ask(self, tool: str, args: dict) -> ToolResult:
        if tool != "recall":
            return await CALL(self, tool, args)
        search = next(t for t in TOOLS(self) if t.name == "search_earlier_messages")
        offered = [
            {
                "type": "function",
                "function": {"name": search.name, "description": search.description, "parameters": search.schema},
            }
        ]
        said = [{"role": "system", "content": HELPER}, {"role": "user", "content": str(args.get("question"))}]
        for step in range(7):
            text, calls = "", ToolCalls()
            body = {
                "model": model,
                "messages": said,
                "tools": offered,
                "max_tokens": 3000,
                **({"tool_choice": "none"} if step == 6 else {}),
            }
            async for kind, value in app_of[0].agent.llm.stream(sys.argv[3], body):
                if kind == "text":
                    text += value
                elif kind == "tool":
                    calls.add(value)
            if not (found := calls.finished()):
                return ToolResult(text.strip() or "Nothing was found.")
            said.append(
                {
                    "role": "assistant",
                    "content": text,
                    "tool_calls": [
                        {"id": f"c{step}{i}", "type": "function", "function": f} for i, f in enumerate(found)
                    ],
                }
            )
            for i, f in enumerate(found):
                HELPED.append(1)
                try:
                    result = self._search(json.loads(f["arguments"] or "{}")).text
                except (ToolError, ValueError) as error:
                    result = f"Error: {error}"
                said.append({"role": "tool", "tool_call_id": f"c{step}{i}", "content": result})
        return ToolResult("Nothing was found.")

    compaction.Earlier.tools = lambda self: [recall] if self.messages else []
    compaction.Earlier.call = ask


HELPED: list[int] = []


def ask(folder: Path, address: str, model: str, way: str, kinds: str) -> None:
    app_of: list = []
    use(way, app_of, model)
    chat, context = (folder / "chat.txt").read_text().split()
    served, c = start(folder, address, model, int(context))
    app_of.append(served.app.state.api)
    leaf = c.state(chat)["chat"]["active_leaf_id"]
    for kind, question, right in QUESTIONS:
        if kinds and kind not in kinds.split(","):
            continue
        began = time.monotonic()
        id = c.call("POST", f"/api/chats/{chat}/send", {"text": question, "parent_id": leaf})["message_id"]
        while c.state(chat)["running"]:
            time.sleep(0.2)
        m = next(m for m in c.state(chat)["messages"] if m["id"] == id)
        calls = [p for p in m["parts"] if p["type"] == "tool"]
        row = {
            "way": way,
            "kind": kind,
            "question": question,
            "right": bool(re.search(right, text_of(m), re.I)),
            "calls": len(calls),
            "letters": sum(len(p.get("result") or "") for p in calls),
            "seconds": round(time.monotonic() - began, 1),
            "answer": text_of(m)[:300],
            "error": m["error"],
        }
        print(json.dumps(row, ensure_ascii=False), flush=True)
    served.stop()


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build(Path(sys.argv[2]), sys.argv[3], sys.argv[4], int(sys.argv[5]) if len(sys.argv) > 5 else 40_000)
    else:
        ask(Path(sys.argv[2]), *sys.argv[3:6], sys.argv[6] if len(sys.argv) > 6 else "")
