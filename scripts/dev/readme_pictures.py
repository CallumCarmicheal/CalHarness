"""Takes the pictures of README.md, with made-up chats and the fake model server of the tests, so nothing in them belongs to anybody.

    .venv-dev/Scripts/python -m pytest -q -p no:cacheprovider scripts/dev/readme_pictures.py

They go to test-output/readme. Look at them, then copy them to docs/media.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from server import transfer
from tests.conftest import client, fake, start_app
from tests.test_asking import call
from tests.test_browser import SHOTS, browser, expect, page
from tests.test_tui import home, play
from tests.test_workfiles import project

OUT = SHOTS / "readme"
MODEL = "Example 27B"  # In place of "Fake Good".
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
        "worked": {"text": "Read the plan and 34 tasks, and found one deadline at risk", "steps": 6},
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
OTHERS = ["Bread that rises overnight", "Rename the holiday photos", "Notes on the tide tables", "A name for the boat"]


def chats(client) -> str:
    """A few titles in the list, and the chat that is shown."""
    client.call("PATCH", "/api/settings", {"default_model": "fake-good", "appearance": {"width": 1000}})
    for title in OTHERS:
        chat = client.new_chat()
        client.send(chat, "hello")
        client.call("PATCH", f"/api/chats/{chat}", {"title": title})
    made = {
        "format": transfer.FORMAT,
        "version": transfer.VERSION,
        "chat": {"title": "Project dashboard", "model": "fake-good"},
        "messages": [
            {"id": "a", "parent_id": None, "role": "user", "parts": [{"type": "text", "text": ASKED}]},
            {
                "id": "b",
                "parent_id": "a",
                "role": "assistant",
                "model": "example-27b",
                "parts": [*WORK, {"type": "text", "text": REPLY}],
                "usage": {"completion_tokens": 1184, "tokens_per_second": 41.6},
            },
        ],
    }
    return client.call("POST", "/api/chats/import", made, expect=201)["id"]


def test_chat(page, client):
    page.set_viewport_size({"width": 1540, "height": 1180})
    chat = chats(client)
    for light in ("light", "dark"):
        page.emulate_media(color_scheme=light)
        page.goto(f"{client.base}/#/chat/{chat}")
        page.reload()
        expect(page.locator(".openui-block svg").first).to_be_visible()
        if page.get_by_role("button", name="Session", exact=True).get_attribute("aria-pressed") == "true":
            page.get_by_role("button", name="Session", exact=True).click()
        page.locator(".scroller").evaluate("e => e.scrollTo(0, 0)")
        page.mouse.move(700, 5)
        page.evaluate(NAMES, [["Fake Good", MODEL]])
        page.wait_for_timeout(1500)
        page.screenshot(path=OUT / f"chat-{light}.png")
        # The same reply with its steps opened.
        reply = page.locator("article").last
        reply.locator(".steps-title").click()
        page.mouse.move(700, 5)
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


def test_terminal(page, client):
    chat = chats(client)
    shown = []

    async def story(s):
        await s.shows("Tasks by month", 20)
        await s.pilot.pause(1)
        shown.append(
            s.app.export_screenshot(title="CalHarness").replace("Fake&#160;Good", MODEL.replace(" ", "&#160;"))
        )

    # In a thread of its own, as the browser has this one.
    with ThreadPoolExecutor(1) as other:
        other.submit(play, client, story, size=(150, 54), chat=chat).result()
    page.set_content(f"<body style='margin:0;background:transparent'>{shown[0]}</body>")
    page.wait_for_timeout(500)
    page.locator("svg").first.screenshot(path=OUT / "terminal.png", omit_background=True)
    page.goto(client.base)
    page.outside.clear()  # The font that the picture names. It is not found, and nothing is sent.
    page.problems.clear()
