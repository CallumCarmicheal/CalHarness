"""A chat of many messages: only what is near the view is drawn, and nothing moves by itself."""

from __future__ import annotations

import copy
import uuid

import pytest
from playwright.sync_api import expect

from .test_browser import SHOTS, browser, finished, page, say  # noqa: F401  (fixtures)

TEXT = "The lighthouse keeper counted the ships again and wrote each name in the *long* book. "
CODE = "\n\n```python\n" + "\n".join(f"step({i})" for i in range(20)) + "\n```"
PAIRS = 100


@pytest.fixture
def long_chat(page, client):
    client.call("PATCH", "/api/settings", {"summaries": False, "smart_titles": False, "suggestions": False})
    chat = client.new_chat()
    client.send(chat, "think field")
    data = client.http.get(f"/api/chats/{chat}/export.json").json()
    ask, reply = data["messages"]
    rows, parent = [], None
    for n in range(PAIRS):
        q, a = copy.deepcopy(ask), copy.deepcopy(reply)
        q["id"], a["id"], q["parent_id"] = uuid.uuid4().hex, uuid.uuid4().hex, parent
        a["parent_id"] = q["id"]
        parent = a["id"]
        q["parts"] = [{"type": "text", "text": f"question {n}."}]
        a["parts"] = [
            {"type": "reasoning", "text": f"thought {n}. {TEXT}", "seconds": 1},
            {"type": "text", "text": f"answer {n}. {TEXT * (n % 7 + 1)}{CODE if n % 3 == 0 else ''}"},
        ]
        rows += [q, a]
    data["messages"], data["active"] = rows, parent
    big = client.http.post("/api/chats/import", json=data).json()["id"]
    page.goto(f"{client.base}/#/chat/{big}")
    expect(page.get_by_text(f"answer {PAIRS - 1}.")).to_be_in_viewport()
    return big


def drawn(page) -> int:
    return page.locator("article:not([data-away])").count()


def test_only_what_is_near_is_drawn_and_nothing_moves(page, long_chat):
    expect(page.locator("article")).to_have_count(PAIRS * 2)
    page.wait_for_timeout(600)
    assert drawn(page) < 110
    # Upwards into messages that were never drawn: what is read moves as far as the scroll, no more and no less.
    worst = page.evaluate("""async () => {
        const el = document.querySelector('.scroller'); let worst = 0;
        for (let i = 0; i < 150; i++) {
            const box = el.getBoundingClientRect();
            const a = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)?.closest('article:not([data-away])');
            const top = a?.getBoundingClientRect().top, from = el.scrollTop;
            el.scrollTop -= 90;
            const by = el.scrollTop - from;
            await new Promise((r) => requestAnimationFrame(r));
            if (a?.isConnected) worst = Math.max(worst, Math.abs(a.getBoundingClientRect().top - (top - by)));
        }
        return worst;
    }""")
    assert worst <= 2
    # After a leap, what is in view is drawn at once and the outlines are gone.
    page.evaluate("document.querySelector('.scroller').scrollTop = 0")
    expect(page.get_by_text("question 0.", exact=True)).to_be_in_viewport()
    page.wait_for_timeout(700)
    assert (
        page.evaluate("""() => { const box = document.querySelector('.scroller').getBoundingClientRect();
        return [...document.querySelectorAll('[data-away]')].filter((a) => { const r = a.getBoundingClientRect(); return r.bottom > box.top && r.top < box.bottom; }).length; }""")
        == 0
    )
    assert drawn(page) < 110
    page.screenshot(path=SHOTS / "long-chat.png")


def test_a_long_chat_keeps_what_was_opened_and_can_be_searched(page, client, long_chat):
    thought = page.locator("article").last.get_by_text("Thought for")
    thought.click()
    expect(page.get_by_text(f"thought {PAIRS - 1}.").last).to_be_visible()
    page.evaluate("document.querySelector('.scroller').scrollTop = 0")
    expect(page.get_by_text("question 0.", exact=True)).to_be_in_viewport()
    # To a message that is not drawn, by its mark.
    page.get_by_role("button", name="Jump to latest").click()
    expect(page.get_by_text(f"answer {PAIRS - 1}.")).to_be_in_viewport()
    page.keyboard.press("Control+Space")
    page.keyboard.press("Backspace")
    page.keyboard.type("#question 50.")
    page.get_by_role("option").filter(has_text="question 50.").first.click()
    expect(page.locator("article.found")).to_contain_text("question 50.")
    expect(page.locator("article.found")).to_be_in_viewport()
    # A reply that is written while the reader is elsewhere does not move them.
    client.send(long_chat, "hello", wait=True)
    expect(page.locator("article").filter(has_text="question 50.")).to_be_in_viewport()
    # The browser's own search needs all of it.
    page.evaluate("dispatchEvent(new KeyboardEvent('keydown', { key: 'f', ctrlKey: true }))")
    expect(page.locator("[data-away]")).to_have_count(0)
    expect(page.locator("article").filter(has_text="question 50.")).to_be_in_viewport()


def test_what_the_user_wrote_is_markdown_and_folds_when_long(page, client):
    chat = client.new_chat()
    client.send(chat, "Some **bold** words\nand a second line\n\n- one\n- two\n\n```python\nprint(1)\n```")
    page.goto(f"{client.base}/#/chat/{chat}")
    mine = page.locator("article.user").first
    expect(mine.locator("strong")).to_have_text("bold")
    expect(mine.locator("li")).to_have_count(2)
    expect(mine.locator(".code-block")).to_contain_text("print(1)")
    first = mine.locator("p").first
    assert first.bounding_box()["height"] > 40  # The line break counts.
    expect(mine.get_by_role("button", name="Show the whole message")).to_have_count(0)

    client.send(chat, "# A long one\n\n" + "\n\n".join(f"Paragraph {n}. {TEXT}" for n in range(40)))
    mine = page.locator("article.user").last
    arrow = mine.get_by_role("button", name="Show the whole message")
    expect(arrow).to_be_visible()
    assert mine.bounding_box()["height"] < 480
    mine.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "asked-folded.png")
    arrow.click()
    assert mine.bounding_box()["height"] > 1000
    less = mine.get_by_role("button", name="Show less")
    less.scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / "asked-open.png")
    less.click()
    expect(mine).to_be_in_viewport()
    assert mine.bounding_box()["height"] < 480
