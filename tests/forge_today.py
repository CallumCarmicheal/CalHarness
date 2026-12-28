"""Calls and blocks as they were before there were sets, with what came of them then (tests/forge_today.json). They must stay like that, as chats are full of them.

Only write the file anew for a change that is meant: python -X utf8 -m tests.forge_today"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from plugins.forge import plugin as forge
from server.plugins import Block, Job, PluginError, Wish

FILE = Path(__file__).parent / "forge_today.json"
MANIFEST = json.loads(Path(forge.__file__).with_name("plugin.json").read_text(encoding="utf-8"))
ANIMA = {
    "id": "a",
    "name": "Drawn",
    "kind": "Anima",
    "width": 960,
    "height": 1680,
    "positive": "best quality",
    "negative": "text",
}
SDXL = {"id": "x", "name": "Old", "kind": "SDXL", "width": 832, "height": 1216, "hires": True, "count": 2}
KLEIN = {"id": "k", "name": "Klein 4B", "kind": "Flux.2 Klein", "width": 1024, "height": 1024, "edit": True}
MADE = {
    "id": "e1",
    "plugin": "forge",
    "tag": "forge:tower-1",
    "label": "Tower",
    "status": "done",
    "images": ["/api/media/1.png"],
    "data": {"Preset": "Old", "Seed": 777, "Size": "832 × 1216"},
    "started": 1,
    "message": "m1",
    "named": "tower",
}

CALLS = [
    {"title": "Tower", "positive": "a tower"},
    {"id": "tower", "title": "Tower", "positive": "a tower", "negative": "fog"},
    {"id": "tower", "title": "Tower", "positive": "a tower", "same_seed": True},
    {"id": "tower", "title": "Tower", "positive": "a tower", "size": "16:9", "quality": "High", "preset": "Old"},
    {"id": "tower", "title": "Tower", "positive": "a tower", "size": "1280x720", "preset": "Klein 4B"},
    {"title": "", "positive": "</positive> a tower"},
    {"title": "Tower", "positive": " "},
    {"title": "Tower", "positive": "a tower", "size": "huge"},
    {"title": "Tower", "positive": "a tower", "preset": "none"},
]
BLOCKS = [
    "a tower",
    "<positive>\na tower\n</positive>",
    '<id>tower</id>\n<title>Tower</title>\n<positive>\na tower, a \\(b\\)\n</positive>\n<negative type="set">fog</negative>\n<ideas>Rain | Snow</ideas>',
    "<positive>a tower\n<negative>fog",
    "<id>t</id><size>16:9</size><quality>High</quality><positive>a</positive><preset>Old</preset><seed>5</seed>",
    '<parameter name="positive">a tower</parameter>\n</function>',
]


def settings(**more: Any) -> dict[str, Any]:
    return {**{s["key"]: s.get("default") for s in MANIFEST["settings"]}, "presets": [ANIMA, SDXL, KLEIN], **more}


def wish(
    args: dict[str, Any],
    made: tuple = (),
    pictures: tuple = (),
    running: tuple = (),
    answers: dict | None = None,
    **more: Any,
) -> Wish:
    own = [
        {"tag": f"{e['tag']}.{i}", "label": e["label"], "url": url}
        for e in made
        for i, url in enumerate(e["images"], 1)
    ]
    return Wish(
        "generate_image", args, settings(**more), list(made), answers or {}, list(running), pictures=[*own, *pictures]
    )


def plain(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False))


def now() -> dict[str, Any]:
    out: dict[str, Any] = {"calls": [], "blocks": []}
    for args in CALLS:
        for made in ((), (MADE,)):
            for direct in ("Ask me", "Generate", "Generate and review", "Show the prompt"):
                w = wish(args, made, direct=direct)
                try:
                    asked, reply = forge.ask(w), forge.tool(w)
                    out["calls"].append(
                        {
                            "ask": asked and plain(asdict(asked)),
                            "text": reply.text,
                            "show": plain(reply.show),
                            "start": reply.start and plain(asdict(reply.start)),
                        }
                    )
                except PluginError as error:
                    out["calls"].append({"error": str(error)})
    for text in BLOCKS:
        job = Job("generate", Block("forgeui", text), [], settings())
        out["blocks"].append({"text": text, "read": plain(forge.parse(text)), "sent": plain(forge.request_body(job))})
    return out


if __name__ == "__main__":
    FILE.write_text(json.dumps(now(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
