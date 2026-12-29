"""A chat for README.md with a picture in it: the real model writes the prompt, the real Forge makes the picture. readme_pictures.py then shows it.

Call: python -X utf8 -u scripts/dev/readme_live.py <chat.db to read the addresses and presets from>
The app runs with a database of its own. It uses the user's model server, Forge and graphics card, so ask them first. Nothing is loaded or unloaded.
It does not use the helpers of the tests: their guard rightly keeps every test away from the real programs.
The chat goes to test-output/readme/scenery.zip."""

import json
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

ASKED = "Write me an image prompt for a desktop picture in 4:3: rain clearing over a mountain lake at sunset. Only the scenery, with nobody in it."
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
        model = next(m["id"] for m in call("GET", "/api/status")["models"] if m["loaded"])
        print("model:", model)
        call("PATCH", "/api/settings", {"default_model": model})
        chat = call("POST", "/api/chats", {"title": "Rain over the lake", "model": model})["id"]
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
        # The button in the chat, as a user presses it.
        with sync_playwright() as p:
            installed = Path(p.chromium.executable_path).exists()
            browser = p.chromium.launch(channel=None if installed else "msedge")
            page = browser.new_page(viewport={"width": 1440, "height": 1100})
            page.context.add_cookies([{"name": c.name, "value": c.value, "url": base} for c in http.cookies.jar])
            page.goto(f"{base}/#/chat/{chat}")
            page.get_by_role("button", name="Generate", exact=True).first.click(timeout=15_000)
            page.wait_for_timeout(2000)
            page.screenshot(path=out / "pressed.png")
            browser.close()
        while (extra := message_now(chat, message)["extras"][-1])["status"] == "running":
            time.sleep(0.5)
        print(extra["status"], extra.get("error"), json.dumps(extra.get("data"))[:500])
        (out / "scenery.png").write_bytes(http.get(extra["images"][0]).content)
        answer = http.post(f"/api/chats/{chat}/export", json={"pack": True})
        (out / "scenery.zip").write_bytes(answer.content)
        print("zip:", len(answer.content))
    finally:
        server.should_exit = True
        thread.join(15)
