"""A chat for README.md with pictures in it from the real Forge. The prompt is by the real model, or written here. readme_pictures.py then shows it.

Call: python -X utf8 -u scripts/dev/readme_live.py <chat.db to read the addresses and presets from> [scenery | versions | mixer]
The app runs with a database of its own. It uses the user's model server, Forge and graphics card, so ask them first. Nothing is loaded or unloaded.
It does not use the helpers of the tests: their guard rightly keeps every test away from the real programs.
The chat goes to test-output/readme/<name>.zip."""

import json
import re
import secrets
import socket
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx2
import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.app import create_app
from server.config import Config

# For each: the title of the chat, what is asked, and the button that makes the pictures.
CHATS = {
    "scenery": (
        "Rain over the lake",
        "Write me an image prompt for a desktop picture in 4:3: rain clearing over a mountain lake at sunset. Only the scenery, with nobody in it.",
        re.compile("^Generate$"),
    ),
    "versions": (
        "One lake, four times",
        "Write me one image prompt of a mountain lake with pine trees, only the scenery with nobody in it. Put four sets into the same block: clear sunset, thunderstorm, winter with snow, and a starry night. Keep the prompt short, and change only what each one needs.",
        re.compile("^Generate all"),
    ),
    "mixer": (
        "Cabin by the lake",
        "Make me a prompt mixer for a wooden cabin by a mountain lake, only the scenery with nobody in it. I want to pick the season, the time of day, the weather and the camera angle, with four short options each that go with each other.",
        re.compile("^Generate$"),
    ),
}
# Replies that were written by hand, so that only Forge is needed: thoughts with their summary and seconds, the reply, and what is picked before the button.
WRITTEN = {
    "versions": (
        (
            "One prompt with four sets, so I write the lake once and let each set replace only light and weather. The words that change have to stand in the prompt as whole phrases: the time of day, the sky, and what the shore looks like.",
            "One prompt for all, and each set only swaps the sky, the light and the shore.",
            6.4,
        ),
        """Four versions of the same lake. The prompt is written once, and each set only changes the sky, the light and the shore, so the place stays the same.

```forgeui
<id>lake-four-ways</id>
<title>One lake, four ways</title>
<size>4:3</size>
<positive>
landscape photograph, still mountain lake, jagged peaks, dark pine forest along the shore, clear sky at sunset, warm orange light on the summits, mossy rocks in the foreground, mirror reflection on the water, wide view, no people, natural colours, fine detail
</positive>
<set>{"title": "Clear sunset"}</set>
<set>{"title": "Thunderstorm", "replace": {"clear sky at sunset": "black storm clouds with a bright lightning bolt", "warm orange light on the summits": "cold grey light, curtains of rain", "mirror reflection on the water": "rough dark water"}}</set>
<set>{"title": "Winter", "replace": {"clear sky at sunset": "pale overcast winter sky, falling snow", "warm orange light on the summits": "soft blue light", "dark pine forest": "snow-covered pine forest", "mossy rocks": "snow-covered rocks", "mirror reflection on the water": "frozen lake"}}</set>
<set>{"title": "Starry night", "replace": {"clear sky at sunset": "clear night sky full of stars, bright milky way", "warm orange light on the summits": "faint moonlight on the summits", "mirror reflection on the water": "stars reflected in the water"}}</set>
<ideas>A wooden pier | Autumn colours | Seen from above | Morning fog</ideas>
```

All four use the same seed, which makes them easy to compare.""",
        (),
    ),
    "mixer": (
        (
            "They want to choose for themselves, so this is a mixer and not four prompts. Every option has to go with every other one. Snowfall would shut out summer, so the weather is only what fits all seasons: clear, light clouds, fog, after rain.",
            "A mixer, with weather that fits every season.",
            5.1,
        ),
        """Pick one from each row, and the prompt changes with it. I left snowfall out of the weather, because it would not go with summer. Winter brings its own snow.

```openui-lang
root = Card([m])
m = PromptMixer("Cabin by the lake", "landscape photograph, small wooden cabin on the shore of a mountain lake, {season}, {time of day}, {weather}, {camera}, warm light in the windows, pine forest, no people, natural colours, fine detail", [a, b, c, d], "person, people, animal, text, watermark")
a = PromptOption("season", ["fresh green spring", "lush summer", "golden autumn trees", "deep winter snow"])
b = PromptOption("time of day", ["pink dawn", "bright midday", "blue hour after sunset", "starry night"])
c = PromptOption("weather", ["clear air", "light clouds", "low fog over the water", "wet ground after rain"])
d = PromptOption("camera", ["wide view from the far shore", "low angle at the water", "seen from above", "close to the porch"])
```

**Surprise me** picks a random one of each, if you would rather not choose.""",
        ("golden autumn trees", "blue hour after sunset", "low fog over the water", "low angle at the water"),
    ),
}
NAME = sys.argv[2] if len(sys.argv) > 2 else "scenery"
TITLE, ASKED, BUTTON = CHATS[NAME]
WIDTH, HEIGHT = 1472, 1104
EMPTY = "person, people, human, figure, silhouette, animal, bird, boat, building, vehicle, text, watermark, signature"

out = ROOT / "test-output/readme"
out.mkdir(parents=True, exist_ok=True)
with sqlite3.connect(f"{Path(sys.argv[1]).resolve().as_uri()}?mode=ro", uri=True) as c:
    kept = {k: json.loads(v) for k, v in c.execute("SELECT key, value FROM settings")}
forge = kept["plugins"]["forge"]["settings"]
usual = next(p for p in forge["presets"] if "anima" in f"{p.get('kind')} {p['name']}".lower())
preset = {k: v for k, v in usual.items() if k not in ("guide", "manual", "edit", "edit_suffix")}
preset |= {
    "name": "Anima",
    "kind": "Anima",
    "shown": "Anima",
    "about": "Landscapes, weather and light.",
    "width": WIDTH,
    "height": HEIGHT,
}
preset["negative"] = f"{EMPTY}, {usual.get('negative', '')}"
(out / "preset.json").write_text(json.dumps(preset), "utf-8")

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
base = f"http://127.0.0.1:{port}"
http = httpx2.Client(base_url=base, headers={"Origin": base}, timeout=30, trust_env=False)


def call(method: str, path: str, body: dict | None = None):
    r = http.request(method, path, json=body or {}) if method != "GET" else http.get(path)
    assert r.status_code < 300, f"{method} {path}: {r.status_code} {r.text}"
    return r.json() if r.content else None


def message_now(chat: str, id: str) -> dict:
    return next(m for m in call("GET", f"/api/chats/{chat}")["messages"] if m["id"] == id)


def written() -> tuple[str, str]:
    """The chat with the reply that stands above."""
    (thought, summary, seconds), text, _ = WRITTEN[NAME]
    now = int(time.time() * 1000)
    parts = [
        {"type": "reasoning", "text": thought, "summary": summary, "seconds": seconds},
        {"type": "text", "text": text},
    ]
    messages = [
        {"id": "asked", "parent_id": None, "role": "user", "parts": [{"type": "text", "text": ASKED}]},
        {"id": "said", "parent_id": "asked", "role": "assistant", "parts": parts, "model": "sample"},
    ]
    chat = {
        "format": "calharness-chat",
        "version": 1,
        "id": secrets.token_hex(16),
        "chat": {"title": TITLE, "model": "sample"},
        "active": "said",
        "messages": [{"status": "done", "created_at": now, **m} for m in messages],
    }
    id = call("POST", "/api/chats/import", chat)["id"]
    return id, call("GET", f"/api/chats/{id}")["messages"][-1]["id"]


def answered() -> tuple[str, str]:
    """The user's model writes the reply."""
    model = next(m["id"] for m in call("GET", "/api/status")["models"] if m["loaded"])
    print("model:", model)
    call("PATCH", "/api/settings", {"default_model": model})
    chat = call("POST", "/api/chats", {"title": TITLE, "model": model})["id"]
    message = call("POST", f"/api/chats/{chat}/send", {"text": ASKED})["message_id"]
    began = time.time()
    while call("GET", f"/api/chats/{chat}")["running"]:
        time.sleep(1)
        if time.time() - began > 400:
            print("still writing:", json.dumps(message_now(chat, message)["parts"])[-600:])
            raise SystemExit("The model takes too long.")
    said = message_now(chat, message)
    print(f"answered after {time.time() - began:.0f} s", said.get("usage"))
    text = "".join(p.get("text", "") for p in said["parts"] if p["type"] == "text")
    print(said["status"], text)
    return chat, message


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
    app = create_app(Config(data_dir=Path(data), port=port, lm_home=Path(data) / "lm-studio"))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    who = {"name": "Me", "email": "me@example.com", "password": secrets.token_hex(12)}
    call("POST", "/api/setup", {"code": app.state.api.users.code, **who})
    try:
        off = dict.fromkeys(("smart_titles", "suggestions", "recaps", "summaries", "compact", "turn_context"), False)
        call("PATCH", "/api/admin/settings", {**off, "lmstudio_url": kept["lmstudio_url"], "ui_mode": "auto"})
        given = {
            **{k: v for k, v in forge.items() if k != "saved_sets"},
            "presets": [preset],
            "default_preset": "",
            "direct": "Show the prompt",
        }
        call("PATCH", "/api/plugins/forge", {"enabled": True, "settings": given})
        time.sleep(3)
        chat, message = written() if NAME in WRITTEN else answered()
        # The button in the chat, as a user presses it.
        with sync_playwright() as p:
            installed = Path(p.chromium.executable_path).exists()
            browser = p.chromium.launch(channel=None if installed else "msedge")
            page = browser.new_page(viewport={"width": 1440, "height": 1100})
            page.context.add_cookies([{"name": c.name, "value": c.value, "url": base} for c in http.cookies.jar])
            page.goto(f"{base}/#/chat/{chat}")
            for choice in WRITTEN[NAME][2] if NAME in WRITTEN else ():
                page.get_by_role("radio", name=choice).click()
            page.get_by_role("button", name=BUTTON).first.click(timeout=15_000)
            page.wait_for_timeout(2000)
            page.screenshot(path=out / f"{NAME}-pressed.png")
            browser.close()
        extras = message_now(chat, message)["extras"]
        while any(e["status"] == "running" for e in extras):
            time.sleep(0.5)
            extras = message_now(chat, message)["extras"]
        pictures = [url for e in extras for url in e["images"]]
        print([(e["status"], e.get("label"), e.get("note")) for e in extras], len(pictures), "pictures")
        for n, url in enumerate(pictures, 1):
            (out / f"{NAME}-{n}.png").write_bytes(http.get(url).content)
        answer = http.post(f"/api/chats/{chat}/export", json={"pack": True})
        (out / f"{NAME}.zip").write_bytes(answer.content)
        print("zip:", len(answer.content))
    finally:
        server.should_exit = True
        thread.join(15)
