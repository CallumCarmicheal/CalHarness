"""The terminal with what auto-approve says, dismissed tasks, the nickname, and pictures for the model."""

from __future__ import annotations

from tui.asking import AskCard
from tui.mixing import _with_hr
from tui.parts import about_auto
from tui.tools import names_in, wrong_names
from tui.windows import Menu

from .test_asking import call
from .test_judge import auto
from .test_tui import Screen, home, play
from .test_tui_around import command, line, on
from .test_tui_making import extras, forge, making, plain
from .test_workfiles import project


def risky(client) -> None:
    """A call that the rules leave to the user. It names a file of the test, and is never allowed."""
    client.send(client.chat, call("files__run", command="echo start\nRemove-Item plan.txt;old"), wait=False)


def test_the_recommendation_comes_by_itself(auto):
    risky(auto)

    async def story(s: Screen):
        await s.shows("Yours to decide: It deletes something.")
        await s.shows("Recommendation: do not allow it as it is.")
        assert "too early" in s.text() and "Get a recommendation" not in s.text()
        await s.pilot.pause(0.5)
        choices = [id for id, _ in s.app.main.query_one(AskCard).choices]
        await s.press(str(choices.index("deny") + 1))
        await s.until(lambda: not s.app.main.query(AskCard), "the end of the question")

    play(auto, story, chat=auto.chat)


def test_the_recommendation_on_request(auto):
    auto.call("PATCH", "/api/settings", {"judge_advice": False})
    risky(auto)

    async def story(s: Screen):
        await s.shows("Get a recommendation from the model")
        assert "Recommendation:" not in s.text()
        card = s.app.main.query_one(AskCard)
        rows = card.query_one("#ask-choices")
        rows.focus()
        await s.pilot.pause(0.5)
        await s.press(str(len(card.choices)))
        await s.shows("Recommendation: do not allow it as it is.")
        assert "Get a recommendation" not in s.text() and card.is_attached and not card.sent
        card.choose("deny")
        await s.until(lambda: not s.app.main.query(AskCard), "the end of the question")

    play(auto, story, chat=auto.chat)


def test_the_recommendation_by_mouse(auto):
    auto.call("PATCH", "/api/settings", {"judge_advice": False})
    risky(auto)

    async def story(s: Screen):
        await s.shows("Get a recommendation from the model")
        card = s.app.main.query_one(AskCard)
        await s.pilot.pause(0.5)
        await s.pilot.click(card.query_one("#ask-choices"), offset=(6, len(card.choices) - 1))
        await s.shows("Recommendation: do not allow it as it is.")
        card.choose("deny")
        await s.until(lambda: not s.app.main.query(AskCard), "the end of the question")

    play(auto, story, chat=auto.chat)


def test_a_long_call_can_be_read_by_keyboard(auto):
    risky(auto)

    async def story(s: Screen):
        await s.shows("Recommendation: do not allow it as it is.")
        about = s.app.main.query_one("#ask-about")
        await s.shows("PgDn shows the rest of it")
        assert "echo start" not in "\n".join(s.text().splitlines()[4:])
        for _ in range(4):
            await s.press("pagedown")
        assert about.scroll_y == about.max_scroll_y > 0
        await s.press("pageup")
        assert about.scroll_y < about.max_scroll_y
        card = s.app.main.query_one(AskCard)
        assert not card.sent
        card.choose("deny")
        await s.until(lambda: not s.app.main.query(AskCard), "the end of the question")

    play(auto, story, chat=auto.chat, size=(60, 24))


def test_what_is_said_of_a_call():
    said = lambda auto, **k: "\n".join(c.plain for c in about_auto(auto, **k))  # noqa: E731
    approved = {"ok": True, "by": "model", "reason": "Wanted.", "seconds": 2, "thought": "Hm.", "answer": "yes"}
    assert said(approved).startswith("Approved by the model: Wanted. (") and "Hm." not in said(approved)
    assert "What the model thought" in said(approved, thoughts=True) and "Answer: yes" in said(approved, thoughts=True)
    asking = {"ok": False, "by": "rules", "reason": "It deletes something.", "asking": True}
    assert "is writing a recommendation" in said(asking, waiting=True) and "writing" not in said(asking)


def test_names_that_are_typed():
    field = {"pattern": r"\d+x\d+( HR)?", "wrong": "Write a size."}
    assert names_in("544x868  HR, , 3x2, 3x2") == ["544x868 HR", "3x2"]
    assert not wrong_names(field, "544x868 hr, 3x2") and wrong_names(field, "3x2, big") == "big: Write a size."


def test_hr_behind_a_size():
    assert _with_hr("544x868 HR") == ("544x868", True) and _with_hr("HR") == ("", True)
    assert _with_hr("portrait") == ("portrait", False) and _with_hr("") == ("", False)


def test_the_nickname(client):
    async def story(s: Screen):
        me = lambda: client.call("GET", "/api/me")["user"]  # noqa: E731
        await command(s, "/settings")
        await on(s, "Your account")
        await s.press("enter")
        await on(s, "Nickname for the model")
        await s.press("enter")
        await line(s, "Captain")
        await s.until(lambda: me()["nickname"] == "Captain", "the nickname")
        await on(s, "Give my name to the model")
        await s.press("enter")
        await s.until(lambda: me()["tell_name"], "the switch")
        await s.shows("nickname is Captain")

    play(client, story)


def test_dismissing_tasks(client, forge):
    chat, message = making(client, forge, "refuse this", "and refuse this", "refuse this too")

    async def story(s: Screen):
        failed = lambda: [t for t in client.call("GET", "/api/tasks")["items"] if t["state"] == "failed"]  # noqa: E731
        await s.until(lambda: len(failed()) == 3, "what did not work")
        await s.press("ctrl+x", "j")
        await s.shows("Did not work")
        await on(s, failed()[0]["what"])
        await s.press("shift+f10")
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.press("d")
        await s.until(lambda: len(failed()) == 2, "that one is gone")
        await s.shows("Dismiss all that did not work")
        await s.press("d")
        await s.until(lambda: not failed(), "that all are gone")

    play(client, story, chat=chat)


def test_the_model_can_see_a_picture_in_the_making(client, forge):
    chat, message = making(client, forge, "an endless sea")

    async def story(s: Screen):
        await s.shows("40%")
        await s.press("ctrl+x", "g")
        await s.press("h")
        await s.until(lambda: extras(client, chat, message)[0].get("wanted"), "that it is wanted")
        await s.press("ctrl+x", "g")
        await s.press("h")
        await s.until(lambda: extras(client, chat, message)[0].get("wanted") is False, "that it is not")
        await s.press("ctrl+x", "g")
        await s.press("s")
        await s.until(lambda: extras(client, chat, message)[0]["status"] != "running", "the end")

    play(client, story, chat=chat)
