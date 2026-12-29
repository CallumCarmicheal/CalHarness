"""How long `/fork-with-edits` takes on a real model, from the start to the diff. The app itself runs here, sandboxed: a data folder of its own that is gone afterwards, a port of its own, and a made-up chat of 52,000 characters. Nothing of the user's is read.

Call: python -X utf8 -u scripts/dev/measure_rewrite.py [seconds at most, 540]
It uses the model that is loaded in the model server at MODEL_SERVER (http://localhost:1234 when left out), and loads nothing. Ask before you run it. Times are reckoned up to 300,000 characters."""

from __future__ import annotations

import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server import store
from server.app import create_app
from server.config import Config
from tests.conftest import Client, Served, free_port

URL, WHOLE = os.environ.get("MODEL_SERVER", "http://localhost:1234"), 300_000
INSTRUCTION = "The program Forge is now called Comfy, everywhere. And all C++ code becomes C#, with the names and the comments kept as far as C# allows."
VERBS, NOUNS = (
    "load resize blend encode sort cache measure split merge scan".split(),
    "Image Queue Palette Header Tile Sampler Report Folder Preset Mask".split(),
)


def texts(seed: int = 5) -> list[tuple[str, str]]:
    r, out = random.Random(seed), []

    def name():
        return r.choice(VERBS) + r.choice(NOUNS) + str(r.randrange(10, 99))

    def code():
        f, t = name(), r.choice(NOUNS)
        return (
            f"```cpp\n// Asks Forge for the {t.lower()} and keeps it.\nstd::vector<{t}> {f}(const std::string& path, int limit) {{\n    std::vector<{t}> found;\n    std::unordered_map<std::string, int> seen;\n"
            f"    for (const auto& entry : std::filesystem::directory_iterator(path)) {{\n        if (static_cast<int>(found.size()) >= limit) break;\n        const auto key = entry.path().stem().string();\n"
            f"        if (seen[key]++ > {r.randrange(1, 9)}) continue;\n        found.push_back({t}{{key, entry.file_size()}});\n    }}\n    std::sort(found.begin(), found.end(), [](const {t}& a, const {t}& b) {{ return a.size > b.size; }});\n    return found;\n}}\n```\n"
        )

    def prose(n, mention):
        lines = [
            f"The {r.choice(NOUNS).lower()} is read once and then {r.choice(VERBS)}d in step {r.randrange(1, 40)}, which took {r.randrange(5, 900)} ms in the last run.",
            f"I would keep `{name()}` small, because the {r.choice(NOUNS).lower()} can be as large as {r.randrange(2, 64)} MB.",
            f"Whether {r.choice(NOUNS).lower()} {r.randrange(2, 90)} needs a second pass is still open.",
            f"Then the {r.choice(NOUNS).lower()} goes to the next step, and nothing waits for it.",
        ]
        out = [
            r.choice(lines)
            + " "
            + (f"Forge answers after {r.randrange(1, 30)} s here. " if mention and k % 4 == 0 else "")
            for k in range(n)
        ]
        return "".join(o + ("\n\n" if k % 5 == 4 else "") for k, o in enumerate(out))

    for n in range(16):
        out.append(("You", prose(2, n % 3 == 0)))
        out.append(("Thought", prose(26, n % 2 == 0)))
        if n % 3 == 1:
            out.append(("Summary", prose(3, n % 2 == 0)))
        out.append(
            (
                "Reply",
                prose(6, n % 2 == 0)
                + ("\n" + code() + "\n" + prose(3, True) + ("\n" + code() if n % 4 == 0 else "") if n % 2 == 0 else ""),
            )
        )
    return out


def chat_of(c, made: list[tuple[str, str]], model: str) -> str:
    chat, at, parts = store.create_chat(c, title="Forge and its images", model=model)["id"], None, []
    for who, text in [*made, ("You", "")]:
        if who == "You":
            if parts:
                at, parts = store.add_message(c, chat, at, "assistant", parts, model=model)["id"], []
            if text:
                at = store.add_message(c, chat, at, "user", [{"type": "text", "text": text}])["id"]
        elif who == "Summary":
            parts[-1]["summary"] = text
        else:
            parts.append({"type": "reasoning" if who == "Thought" else "text", "text": text})
    return chat


def main(most: float) -> None:
    model = next(
        m["id"]
        for m in httpx2.get(f"{URL}/v1/models", timeout=5).json()["data"]
        if m.get("status", {}).get("value") == "loaded"
    )
    made = texts()
    size = sum(len(t) for _, t in made)
    print(
        f"{model}\n{len(made)} texts, {size:,} characters, {sum('Forge' in t or '```cpp' in t for _, t in made)} touched",
        flush=True,
    )
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        port = free_port()
        app = create_app(Config(data_dir=Path(folder), port=port, lm_home=None))
        served, client = Served(app, port), Client(port)
        try:
            api = app.state.api
            client.enter(api.users.code)
            off = dict.fromkeys(
                ("smart_titles", "suggestions", "recaps", "summaries", "library_summaries", "compact", "monitor_log"),
                False,
            )
            client.call("PATCH", "/api/settings", {"lmstudio_url": f"{URL}/v1", "default_model": model, **off})
            db = (
                store.connect(Path(folder) / "chat.db")
                if hasattr(store, "connect")
                else __import__("sqlite3").connect(Path(folder) / "chat.db", timeout=20)
            )
            db.row_factory = __import__("sqlite3").Row
            with db:
                chat = chat_of(db, made, model)
                db.execute("UPDATE chats SET workspace_id = (SELECT id FROM workspaces LIMIT 1) WHERE id = ?", (chat,))
            db.close()
            calls, ask = [], api.rewriter._ask

            async def timed(settings, model, info, messages, size, chat_id):
                began = time.monotonic()
                answer = await ask(settings, model, info, messages, size, chat_id)
                calls.append((time.monotonic() - began, sum(len(m["content"]) for m in messages), len(answer)))
                return answer

            api.rewriter._ask = timed
            end = time.monotonic() + most

            def until(phase: str, name: str) -> dict:
                began, first, said = time.monotonic(), len(calls), 0.0
                while True:
                    state = client.call("GET", f"/api/chats/{fork}/rewrite")
                    over = time.monotonic() > end
                    if state["phase"] == phase or state["paused"] or over:
                        break
                    if time.monotonic() - said > 20:
                        said = time.monotonic()
                        print(
                            f"   {name}: {state['done']} of {state['total']}, {state['left']} s left as it says",
                            flush=True,
                        )
                    time.sleep(0.5)
                took, mine = time.monotonic() - began, calls[first:]
                print(
                    f"== {name}: {took:.0f} s, {len(mine)} requests, {sum(c[2] for c in mine):,} characters written, {state['done']} of {state['total']} done{' (stopped, time was up)' if over else ''}{' PAUSED: ' + state['paused'] if state['paused'] else ''}\n"
                    f"   300,000 characters: about {took / size * WHOLE / 60:.1f} minutes{', if the rest is as fast: ' + format(took / max(state['done'], 1) * state['total'] / size * WHOLE / 60, '.1f') if over else ''}",
                    flush=True,
                )
                return {**state, "over": over or bool(state["paused"])}

            fork = client.call("POST", f"/api/chats/{chat}/rewrite", {"instruction": INSTRUCTION})["id"]
            ready = until("ready", "looking through it")
            print(
                f"   words: {ready['words']}\n   rules: {ready['rules'][:900]}\n   texts: { {s: sum(i['state'] == s for i in ready['items']) for s in ('touched', 'words', 'same')} }",
                flush=True,
            )
            if not ready["over"]:
                client.call(
                    "PATCH",
                    f"/api/chats/{fork}/rewrite",
                    {
                        "action": "write",
                        "rules": ready["rules"],
                        "words": ready["words"],
                        "chosen": [i["n"] for i in ready["items"] if i["state"] in ("touched", "words")],
                    },
                )
                review = until("review", "rewriting")
                new = [
                    r[0]
                    for r in __import__("sqlite3")
                    .connect(Path(folder) / "chat.db")
                    .execute("SELECT coalesce(new, old) FROM rewrite_items WHERE chat_id = ?", (fork,))
                ]
                whole = "\n".join(new)
                left = len(re.findall(r"\bForge\b", whole))
                cpp = sum(bool(re.search("```cpp|std::", t)) for t in new)
                print(
                    f"   states: { {s: sum(i['state'] == s for i in review['items']) for s in ('changed', 'same', 'failed', 'touched')} }, notes: {[i['note'] for i in review['items'] if i['note']][:5]}\n"
                    f"   left over: Forge {left} times, C++ in {cpp} texts",
                    flush=True,
                )
            client.call("DELETE", f"/api/chats/{fork}/rewrite")  # Nothing goes on at the model server.
        finally:
            served.stop()


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 540)
