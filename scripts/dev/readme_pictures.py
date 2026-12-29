"""Takes the pictures of README.md, with made-up chats and the fake model server of the tests, so nothing in them belongs to anybody.

    .venv-dev/Scripts/python -m pytest -q -p no:cacheprovider scripts/dev/readme_pictures.py

They go to test-output/readme. Look at them, then copy them to docs/media.
The one with a picture from Forge first needs readme_live.py, which uses the real model and the real Forge.
"""

from __future__ import annotations

import base64
import io
import json
import random
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from server import transfer
from tests import fake_lmstudio
from tests.conftest import client, fake, start_app
from tests.test_asking import call
from tests.test_browser import SHOTS, browser, expect, page
from tests.test_tui import home, play
from tests.test_tui_pictures import drawn, read_sixel
from tests.test_workfiles import project
from tests.test_workspaces import make

OUT = SHOTS / "readme"
LIVE = "Qwen4 35B A3B"  # That wrote the prompt of the picture from Forge.
MODEL = "Qwen3.8 27B"  # In place of "Fake Good".
NAMES = """(names) => { const w = document.createTreeWalker(document.body, 4), all = [];
    while (w.nextNode()) all.push(w.currentNode);
    for (const n of all) for (const [was, is] of names) n.data = n.data.replace(new RegExp(was, "g"), is); }"""

EXAMPLE = r"Remove-Item -Recurse C:\Projects\Example;output.txt"
REASON = r"The ; ends the path too early. This would delete the whole folder C:\Projects\Example, not the file output.txt in it."
ASKED = "Where does the project stand? Put it all on one page."
REPLY = """Here is the quarter so far. One thing needs a decision this week: the old API goes away on 15 January.

```openui-lang
root = Card([title, summary, warning, tags, charts, table, next])
title = CardHeader("Project Dashboard", "Q1 2027 overview")
summary = EntityList([
  {left: "Active tasks", right: "14", rightVariant: "number"},
  {left: "Completed this month", right: "8", rightVariant: "number"},
  {left: "Budget used", right: "67%", rightVariant: "number"}
], null, {left: "Overview", right: "This week"}, {left: "Sprint 12", right: "12 Jan – 26 Jan 2027"})
warning = Callout("warning", "Risk", "The third-party API (v3) ends on 15 Jan 2027. The move has to be done before then.")
tags = TagBlock(["API", "Mobile", "Design", "QA", "DevOps"], "sm")
charts = Grid([bar, pie, radar], 3)
bar = [h1, barChart]
pie = [h2, pieChart]
radar = [h3, radarChart]
h1 = TextContent("Tasks by month", "small-heavy")
h2 = TextContent("Budget split", "small-heavy")
h3 = TextContent("Team comparison", "small-heavy")
barChart = BarChart(["Jan", "Feb", "Mar"], [Series("Done", [3, 5, 4]), Series("Planned", [4, 6, 5])], "grouped", "Month", "Tasks")
pieChart = PieChart(["Design", "Dev", "QA", "Ops"], [30, 40, 15, 15], "donut")
radarChart = RadarChart(["Speed", "Care", "Innovation", "Focus"], [Series("Team A", [8, 7, 6, 9]), Series("Team B", [6, 8, 7, 5])])
table = Table([Col("Task", ["API integration", "UI redesign", "Performance audit", "Mobile app"]), Col("Status", ["In progress", "Done", "In progress", "Blocked"]), Col("Due", ["15 Jan 2027", "12 Jan 2027", "20 Jan 2027", "25 Jan 2027"]), Col("Owner", ["Alice", "Bob", "Carol", "Dave"])])
next = FollowUpBlock([FollowUpItem("What blocks the mobile app?"), FollowUpItem("Plan the move to the new API")])
```"""


def thought(text: str, summary: str, seconds: float) -> dict:
    return {"type": "reasoning", "text": text, "summary": summary, "seconds": seconds}


def used(server: str, tool: str, result: str, **given) -> dict:
    return {
        "type": "tool",
        "call_id": f"{tool}-{len(result)}",
        "name": f"{server}__{tool}",
        "server": server,
        "tool": tool,
        "args": given,
        "input": given,
        "status": "done",
        "result": result,
    }


WORK = [
    {
        **thought(
            "The user wants one page. The tasks are in tasks.csv and the plan in plan.md, so I read both first.",
            "I read the plan and the task list before drawing anything.",
            6.2,
        ),
        "worked": {"text": "Read the plan and 34 tasks, and found one deadline at risk", "steps": 7},
    },
    used("files", "read", "# Plan\n\nSprint 12 runs from 12 to 26 January.", path="Project/plan.md"),
    used(
        "files", "read", "task,status,due,owner\nAPI integration,in progress,2027-01-15,Alice", path="Project/tasks.csv"
    ),
    thought(
        "The API integration is due on the day that v3 ends. I should check what the notes say about the move.",
        "The API task is due on the very day that the old API ends, so I looked for notes about it.",
        4.8,
    ),
    used("files", "search", "notes/api.md:12: v3 ends on 15 January 2027", text="v3", path="Project/notes"),
    thought(
        "Three small charts side by side, then a table of the four open tasks. The risk goes above them.",
        "I put the risk above the charts, as it needs a decision first.",
        3.1,
    ),
]
IN_PROJECT = ["Move to API v4", "Release notes for 2.4"]
OTHERS = ["Bread that rises overnight", "Rename the holiday photos", "Notes on the tide tables"]
LOOK = {"theme": "ember", "backdrop": "glow", "width": 1000}
# Above everything, also the menu, which lies in the browser's top layer.
CURSOR = """([x, y]) => {
    document.body.insertAdjacentHTML("beforeend", `<div id="cursor" popover="manual" style="position:fixed;inset:auto;margin:0;padding:0;border:0;
        background:none;overflow:visible;pointer-events:none;left:${x}px;top:${y}px"><svg width="22" height="32" viewBox="0 0 11 16" style="display:block">
        <path d="M.5.5v12.5l3-3 2 5 2-1-2-5h4z" fill="#fff" stroke="#000" stroke-width=".8"/></svg></div>`);
    document.getElementById("cursor").showPopover();
}"""


def message(id: str, before: str | None, role: str, *parts: dict, **more) -> dict:
    return {"id": id, "parent_id": before, "role": role, "parts": list(parts), **more}


def chats(client, root) -> str:
    """A mounted folder with the chat that is shown and its agent, other chats, and one that waits for an answer."""
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "appearance": LOOK, "ui_mode": "off"})
    for own in ("user", "files", "chats"):
        client.call("PATCH", f"/api/servers/{own}", {"enabled": True})
    mount = make(client, "workspaces/default/mounts", {"path": str(root), "access": "rw"})
    for title in [*OTHERS, *IN_PROJECT]:
        chat = client.new_chat(**({"mount_id": mount} if title in IN_PROJECT else {}))
        client.send(chat, "hello")
        client.call("PATCH", f"/api/chats/{chat}", {"title": title})
    waits = client.new_chat(title="A name for the boat")
    question = {"question": "Which name do you like best?", "choices": ["Heron", "Marigold"]}
    client.send(waits, f"call user__ask_user {json.dumps(question)}", wait=False)
    say = {"type": "text", "text": "Compare the notes on v3 and v4, and list what changes for us."}
    agent = {
        "id": "agent",
        "chat": {"title": "Compare API v3 and v4", "model": "fake-good"},
        "messages": [
            message("c", None, "user", {**say, "from": {"chat": "main", "title": "", "kind": "agent", "hops": 1}}),
            message("d", "c", "assistant", {"type": "text", "text": "Three calls have new names."}, model="fake-good"),
        ],
    }
    asked = used("chats", "run_agent", "Three calls have new names.", task=say["text"])
    asked["data"] = {"chat": {"id": "agent", "title": "Compare API v3 and v4", "agent": True}}
    usage = {"prompt_tokens": 1240, "completion_tokens": 1184, "tokens_per_second": 36.4}
    reply = [*WORK[:-1], asked, WORK[-1], {"type": "text", "text": REPLY}]
    made = {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "id": "main",
        "chat": {"title": "Project dashboard", "model": "fake-good"},
        "messages": [
            message("a", None, "user", {"type": "text", "text": ASKED}),
            message("b", "a", "assistant", *reply, model="fake-good", usage=usage),
        ],
        "agents": [agent],
    }
    chat = client.call("POST", "/api/chats/import", made, expect=201)["id"]
    client.call("PATCH", f"/api/chats/{chat}", {"mount_id": mount})
    return chat


def test_chat(page, client, tmp_path):
    root = tmp_path / "Website"
    root.mkdir()
    page.set_viewport_size({"width": 1920, "height": 1200})
    chat = chats(client, root)
    page.emulate_media(color_scheme="dark")
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    settings = page.get_by_role("button", name="Chat settings", exact=True)
    if settings.get_attribute("aria-pressed") != "true":
        settings.click()
    pie = page.locator(".openui-block .chart-box").nth(1).locator("svg").first
    expect(pie).to_be_visible()
    page.evaluate(NAMES, [["Fake Good|fake-good", MODEL]])
    page.locator(".scroller").evaluate("e => e.scrollTo(0, 96)")
    page.wait_for_timeout(1500)
    box = pie.bounding_box()
    at = box["x"] + box["width"] * 0.36, box["y"] + box["height"] * 0.8
    page.mouse.move(*at)
    page.wait_for_timeout(600)
    page.mouse.click(*at, button="right")
    expect(page.get_by_role("menu")).to_be_visible()
    page.evaluate(CURSOR, list(at))
    page.wait_for_timeout(700)
    page.screenshot(path=OUT / "chat.png")
    page.keyboard.press("Escape")
    settings.click()
    # The same reply with its steps opened.
    reply = page.locator("article").last
    reply.locator(".steps-title").click()
    for light in ("light", "dark"):
        page.emulate_media(color_scheme=light)
        page.mouse.move(900, 5)
        page.wait_for_timeout(700)
        box, end = reply.bounding_box(), page.get_by_text("Here is the quarter so far").bounding_box()
        page.screenshot(
            path=OUT / f"steps-{light}.png",
            clip={
                "x": box["x"] - 20,
                "y": box["y"] - 14,
                "width": box["width"] + 40,
                "height": end["y"] + end["height"] + 28 - box["y"],
            },
        )


GB = 1024**3


def measured() -> dict:
    """What the monitor would tell on a computer with an RTX 3090. Every number is made up."""
    chance, now = random.Random(7), time.time()

    def near(value: float, by: float) -> float:
        return round(value + chance.uniform(-by, by), 1)

    history, heat = [], 47.0
    for i in range(180):
        # Two replies, with the prompt read at the start of each.
        read, write = i in range(24, 31) or i in range(112, 119), i in range(31, 88) or i in range(119, 180)
        busy = read or write
        heat += (69.4 - heat) / 14 if busy else (47 - heat) / 22
        history.append(
            {
                "at": now - 180 + i,
                "speed": near(36.4, 1.2) if write else 0,
                "read": near(912, 40) if read else 0,
                "load": [near(97, 2) if busy else near(4, 3)],
                "memory": [near(21.3, 0.05) * GB],
                "temperature": [round(heat)],
                "power": near(338, 9) if busy else near(34, 4),
                "pcie": near(210, 60) * 1024**2 if read else near(9, 4) * 1024**2,
                "cpu": near(17, 4) if busy else near(5, 2),
                "ram": near(27.4, 0.2) * GB,
                "disk": (near(40, 9) if read else near(1.5, 0.6)) * 1024**2,
                "programs": {"Strata": [19.6 * GB, 5.8 * GB], "CalHarness": [None, 0.2 * GB]},
            }
        )

    def program(name: str, vram: float | None, ram: float, count: int = 1, known: bool = False) -> dict:
        held = vram and vram * GB
        return {"name": name, "known": known, "vram": held, "ram": ram * GB, "count": count, "processes": []}

    def row(ago: int, what: str, prompt: int, reused: int, output: int, speed: float, wh: float) -> dict:
        seconds = round((prompt - reused) / 912 + output / speed, 1)
        return {
            "id": str(ago), "ended": now - ago, "what": what, "model": "qwen3.8-27b", "status": "done", "prompt": prompt,
            "reused": reused, "output": output, "speed": speed, "read_speed": near(912, 45), "seconds": seconds,
            "accepted": None, "drafted": None, "wh": wh,
        }  # fmt: skip

    config = {"context_length": 65536, "parallel": 2, "vision": True}
    days = [time.strftime("%Y-%m-%d", time.localtime(now - d * 86400)) for d in range(21)]
    return {
        "state": "generating",
        "running": [
            {"what": "Reply", "phase": "writing", "tokens": 2214, "speed": 36.7, "seconds": 67.4, "reading": None,
             "prompt": {"read": 18240, "total": 18240, "reused": 11904, "speed": 905, "seconds_left": 0}}
        ],
        "queued": 0,
        "hardware": {
            "gpus": [
                {"name": "NVIDIA GeForce RTX 3090", "load": 98, "memory": {"used": 21.3 * GB, "total": 24 * GB},
                 "temperature": 69, "fan": 62, "power": 341, "power_limit": 350,
                 "pcie": {"gen": 4, "lanes": 16, "into": 11 * 1024**2, "out": 6 * 1024**2}}
            ],
            "cpu": {"name": "AMD Ryzen 9 5900X 12-Core Processor", "cores": 12, "threads": 24, "load": 18},
            "ram": {"used": 27.4 * GB, "total": 64 * GB},
            "disk": {"read": 2.4 * 1024**2, "write": 1.1 * 1024**2},
        },
        "models": [
            {"id": "qwen3.8-27b", "name": MODEL, "loaded": True, "context_length": 65536,
             "details": {"engine": "Strata", "architecture": "qwen3", "size": 16.5 * GB, "config": config}}
        ],
        "cache": None,
        "log": True,
        "others": False,
        "server": {"id": "strata", "name": "Strata", "features": ["load", "timings", "thinks", "slots"], "load_options": []},
        "programs": [
            program("Strata", 19.6, 5.8, 2, True),
            program("CalHarness", None, 0.2, 2, True),
            program("Firefox", 0.6, 3.9, 14),
            program("Visual Studio Code", 0.3, 2.1, 11),
            program("Desktop Window Manager", 0.4, 0.1),
            program("Explorer", 0.1, 0.3),
        ],
        "point": history[-1],
        "history": history,
        "rows": [
            row(92, "Reply", 11904, 6412, 1893, 36.4, 5.6),
            row(148, "Suggestions", 6530, 6412, 48, 37.1, 0.2),
            row(151, "Reply", 6412, 1180, 1184, 36.9, 3.6),
            row(196, "Title", 214, 0, 9, 38.2, 0.1),
            row(840, "Reply", 24108, 21950, 962, 34.8, 2.9),
            row(1130, "Reply", 21950, 0, 1410, 35.1, 6.0),
        ],
        "energy": {d: {"wh": near(74, 40), "requests": chance.randint(18, 70), "tokens": chance.randint(16000, 52000)} for d in days},
    }  # fmt: skip


def test_monitor(page, client, tmp_path):
    (tmp_path / "Website").mkdir()
    chats(client, tmp_path / "Website")
    client.call("PATCH", "/api/settings", {"energy_price": 0.27, "energy_currency": "GBP"})
    page.set_viewport_size({"width": 1920, "height": 1200})
    page.emulate_media(color_scheme="dark")
    page.add_init_script(
        f"const told = {json.dumps(measured())};"
        """const Real = window.EventSource;
        window.EventSource = function (url) {
            if (!String(url).includes("monitor")) return new Real(url);
            setTimeout(() => this.onmessage({ data: JSON.stringify(told) }), 50);
            this.close = () => {};
        };"""
    )
    page.goto(client.base)
    page.get_by_role("button", name="Monitor", exact=True).click()
    page.locator(".monitor").get_by_label("Detailed").check()
    page.evaluate(NAMES, [["Fake Good|fake-good", MODEL]])
    page.mouse.move(900, 5)
    page.wait_for_timeout(900)
    page.screenshot(path=OUT / "monitor.png")


def test_question(page, client, project):
    page.set_viewport_size({"width": 1500, "height": 900})
    client.call("PATCH", "/api/settings", {"default_model": "fake-good"})
    client.call("PUT", "/api/permissions", {"server": "files", "tool": "run", "policy": "ask"})
    chat = client.chat
    client.call(
        "PATCH",
        f"/api/chats/{chat}",
        {"overrides": {"approval": "auto"}, "access": {client.mount: "rwx"}, "title": "Tidy up"},
    )
    client.send(chat, call("files__run", command="Remove-Item plan.txt;old"), wait=False)
    for light in ("light", "dark"):
        page.emulate_media(color_scheme=light)
        page.goto(f"{client.base}/#/chat/{chat}")
        page.reload()
        ask = page.locator(".tool-ask")
        expect(ask).to_contain_text("Recommendation: do not allow it as it is.")
        # What really waits is harmless and is never allowed. The picture shows a better example, which is only text.
        # The folder is a temporary one with the name of whoever runs this in it.
        page.evaluate(
            NAMES,
            [
                ["The ; ends the path too early, so this deletes plan.txt.", REASON],
                ["Remove-Item plan.txt;old", EXAMPLE],
                ["[A-Z]:[\\\\/][^\\s]*[\\\\/]Project$", "C:/Projects/Example"],
            ],
        )
        page.wait_for_timeout(500)
        box = ask.bounding_box()
        page.screenshot(
            path=OUT / f"question-{light}.png",
            clip={"x": box["x"] - 34, "y": box["y"] - 16, "width": box["width"] + 50, "height": box["height"] + 32},
        )
    client.call("POST", f"/api/chats/{chat}/stop", expect=None)


def brought(client, name: str = "scenery") -> str:
    """A chat that readme_live.py brought, with its pictures."""
    if not (file := OUT / f"{name}.zip").exists():
        pytest.skip("readme_live.py was not run")
    client.call(
        "PATCH",
        "/api/settings",
        {"default_model": "fake-good", "appearance": {**LOOK, "width": 860}, "ui_mode": "auto"},
    )
    client.call(
        "PATCH",
        "/api/plugins/forge",
        {
            "enabled": True,
            "settings": {"url": client.fake_url, "presets": [json.loads((OUT / "preset.json").read_text("utf-8"))]},
        },
    )
    with zipfile.ZipFile(file) as z:
        for name in z.namelist():
            if name.startswith("media/"):
                data = base64.b64encode(z.read(name)).decode()
                client.call("POST", "/api/chats/import/picture", {"data": data}, expect=201)
        chat = json.loads(z.read("chat.json"))
    chat["chat"]["model"] = "fake-good"
    for m in chat["messages"]:
        if m.get("model"):
            m["model"] = "fake-good"
    return client.call("POST", "/api/chats/import", chat, expect=201)["id"]


@pytest.mark.parametrize(
    ("name", "to", "model", "high"),
    [("scenery", "forge", LIVE, 1440), ("versions", "forge-sets", MODEL, 1860), ("mixer", "forge-mixer", MODEL, 1520)],
)
def test_forge(page, client, monkeypatch, name, to, model, high):
    monkeypatch.setitem(fake_lmstudio.LOADED, "fake-good", {"context_length": 65536})
    chat = brought(client, name)
    page.set_viewport_size({"width": 1440, "height": high})
    page.emulate_media(color_scheme="dark")
    page.goto(f"{client.base}/#/chat/{chat}")
    page.reload()
    expect(page.locator("article").last.locator("img").first).to_be_visible()
    if (panel := page.get_by_role("button", name="Close sidebar")).count():
        panel.click()
    if name == "versions":  # This one shows what it changes in the prompt.
        page.get_by_role("button", name="Winter", exact=True).first.click()
        page.mouse.move(5, 700)
    page.evaluate(NAMES, [["Fake Good|fake-good", model]])
    page.wait_for_timeout(1500)
    page.screenshot(path=OUT / f"{to}.png")


def test_scenery_in_the_terminal(page, client):
    """A terminal that can show Sixel gets the picture itself. What is sent to it is read back here and laid where it stands."""
    chat, shown = brought(client), {}

    async def story(s):
        s.app.options.set("picture_height", 26)
        await drawn(s, 1)
        s.app.pictures.can = "sixel"
        s.app.refresh(layout=True)
        await s.pilot.pause(2)
        [seen] = await drawn(s, 1)
        said = [re.search(r"\x1bP0;1;0q.*?\x1b\\", "".join(p.text for p in line), re.S)[0] for line in seen.last.fine]
        lines = [read_sixel(one) for one in said]
        whole = Image.new("RGB", (lines[0].width, sum(i.height for i in lines)))
        top = 0
        for one in lines:
            whole.paste(one, (0, top))
            top += one.height
        out = io.BytesIO()
        whole.save(out, "PNG")
        shown.update(
            picture=base64.b64encode(out.getvalue()).decode(),
            at=seen.region,
            text=s.app.export_screenshot(title="CalHarness"),
        )

    with ThreadPoolExecutor(1) as other:
        other.submit(play, client, story, size=(130, 46), chat=chat).result()
    svg, at = shown["text"].replace("Fake&#160;Good", LIVE.replace(" ", "&#160;")), shown["at"]
    # A letter of this picture is 12.2 wide and 24.4 high.
    laid = f'<image href="data:image/png;base64,{shown["picture"]}" x="{at.x * 12.2}" y="{at.y * 24.4}" width="{at.width * 12.2}" height="{at.height * 24.4}" preserveAspectRatio="none"/>'
    svg = re.sub(r"(</g>\s*</g>\s*</svg>)", lambda m: laid + m[1], svg)
    page.set_content(f"<body style='margin:0;background:transparent'>{svg}</body>")
    page.wait_for_timeout(500)
    page.locator("svg").first.screenshot(path=OUT / "terminal-forge.png", omit_background=True)
    page.goto(client.base)
    page.outside.clear()
    page.problems.clear()
