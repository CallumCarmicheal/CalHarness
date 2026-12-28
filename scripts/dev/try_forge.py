"""Real pictures from a real Forge, for what the tests only try with a fake one: a draft that is finished, edits by sets and an edit into another shape.

Call: python -X utf8 -u scripts/dev/try_forge.py <folder for the pictures> <chat.db to read the settings of the plugin from> [finish] [edits] [shape]
The app runs with a database of its own and a fake model. It uses the user's Forge and graphics card, so ask them first."""

import json
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.app import create_app  # noqa: E402
from server.config import Config  # noqa: E402
from tests.conftest import Client, Served, free_port  # noqa: E402
from tests.fake_lmstudio import create_fake  # noqa: E402

out, db, which = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:] or ["finish", "edits", "shape"]
out.mkdir(parents=True, exist_ok=True)
row = (
    sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    .execute("SELECT value FROM settings WHERE key = 'plugins'")
    .fetchone()
)
settings = json.loads(row[0])["forge"]["settings"]
presets = settings["presets"]
print(
    "presets:",
    [
        (p["id"], p["name"], p["kind"], p.get("width"), p.get("height"), "hires" if p.get("hires") else "")
        for p in presets
    ],
)
usual = next((p for p in presets if p["id"] == settings.get("default_preset")), presets[0])
editor = next((p for p in presets if "klein" in p["kind"].lower()), None) or next(
    (p for p in presets if p.get("edit")), None
)

fake, port = Served(create_fake(), free_port()), free_port()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
    app = Served(create_app(Config(data_dir=Path(data), port=port, lm_home=Path(data) / "lm-studio")), port)
    client = Client(port)
    client.enter(app.app.state.api.users.code)
    try:
        client.call(
            "PATCH",
            "/api/admin/settings",
            {
                "smart_titles": False,
                "suggestions": False,
                "recaps": False,
                "summaries": False,
                "compact": False,
                "lmstudio_url": f"http://127.0.0.1:{fake.port}/v1",
                "ui_mode": "off",
                "turn_context": False,
            },
        )
        client.call(
            "PATCH",
            "/api/plugins/forge",
            {"enabled": True, "settings": {k: v for k, v in settings.items() if k != "saved_sets"}},
        )
        chat = client.new_chat()
        message = client.send(chat, "a card")

        def press(name, **body):
            before, start = len(client.message(chat, message)["extras"] or []), time.time()
            r = client.http.post(
                f"/api/messages/{message}/plugin",
                json={"plugin": "forge", **({"source": body["title"]} if "title" in body else {}), **body},
                headers={"Origin": client.base},
            )
            if r.status_code >= 300:
                return print(name, "REFUSED", r.text)
            while time.time() - start < 600:
                e = client.message(chat, message)["extras"][before]
                if e["status"] != "running":
                    break
                time.sleep(0.5)
            print(
                f"{name}: {e['status']} in {time.time() - start:.0f} s, #{e['tag']}, {json.dumps(e.get('data'), ensure_ascii=False)[:700]} {e.get('error') or e.get('text') or ''}"[
                    :1100
                ]
            )
            for n, url in enumerate(e.get("images") or [], 1):
                (out / f"{name}-{n}.png").write_bytes(client.http.get(url).content)
            return e

        car = "a blue sports car parked on a wet harbour quay in the evening, lamps, old brick warehouses"
        first = None
        if "finish" in which:
            first = press(
                "draft",
                action="generate",
                text=car,
                title="Car",
                data={"id": "car", "preset": usual["id"], "hires": "off", "seed": 4242, "count": 2},
            )
            if first:
                press("finished", action="finish", of=first["id"], number=2)
        if {"edits", "shape"} & set(which):
            assert editor, "no preset can edit"
            first = first or press(
                "draft",
                action="generate",
                text=car,
                title="Car",
                data={"id": "car", "preset": usual["id"], "hires": "off", "seed": 4242},
            )
            tags = [f"{first['tag']}.1"]
            if "edits" in which:
                for colour in ("red", "green"):
                    press(
                        f"edit-{colour}",
                        action="edit",
                        text=f"Make the car {colour}. Keep everything else the same.",
                        title=f"Car {colour}",
                        pictures=tags,
                        data={"id": f"car-{colour}", "preset": editor["id"]},
                    )
            if "shape" in which:
                press(
                    "shape",
                    action="edit",
                    text="Extend the picture to both sides: more of the quay and the warehouses. Keep the car as it is.",
                    title="Car wide",
                    pictures=tags,
                    data={"id": "car-wide", "preset": editor["id"], "width": 1344, "height": 768},
                )
    finally:
        app.stop()
        fake.stop()
