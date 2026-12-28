"""Sharing in the page: making links, what others see, the exported file by itself, and live views in the side panel and in a tab."""

from __future__ import annotations

import base64
import re

from .fake_mcp import png
from .test_browser import SHOTS, browser, choose_model, expect, finished, last, page, say  # noqa: F401
from .test_browser_live import CLOCK, show
from .test_links import PARTS, change
from .test_public import HOST, app, cloudflared, outside  # noqa: F401
from .test_users import visitor

BLOCK = 'root = Card([title, chart])\ntitle = CardHeader("Lamps", "By height")\nchart = BarChart(["Red", "Blue"], [Series("cm", [40, 25])])'


def prepared(page, client, tmp_path, text):
    chat = client.new_chat()
    client.send(
        chat,
        "hello",
        attachments=[
            client.call("POST", "/api/attachments", {"name": "a.png", "data": base64.b64encode(png()).decode()})
        ],
    )
    client.call("PATCH", f"/api/chats/{chat}", {"title": "The lamps"})
    change(tmp_path, client.state(chat)["chat"]["active_leaf_id"], [*PARTS[:2], {"type": "text", "text": text}])
    return chat


def looks_right(page):
    expect(page.get_by_role("heading", name="The lamps")).to_be_visible()
    expect(page.locator("article")).to_have_count(2)
    expect(page.locator(".attachments img")).to_be_visible()
    assert page.locator(".attachments img").evaluate("async (e) => { await e.decode(); return e.naturalWidth; }") == 120
    expect(page.locator(".openui-block").first.get_by_text("Lamps", exact=True)).to_be_visible()
    expect(page.locator(".openui-block svg path, .openui-block svg rect").first).to_be_attached()
    frame = page.frame_locator("iframe.live-view")
    expect(frame.locator("#o")).to_have_text("6")
    frame.locator("#more").click()
    expect(page.get_by_role("button", name="Regenerate")).to_have_count(0)


def test_a_link_until_a_date_and_time(page, client, tmp_path):
    chat = prepared(page, client, tmp_path, "Hello")
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “The lamps”")
    box.get_by_role("button", name="Add a new one").click()
    box.get_by_label("It stops working", exact=True).select_option("At a date and time…")
    when, make = box.get_by_label("Date and time it stops working"), box.get_by_role("button", name="Make a link")
    assert page.evaluate("(v) => new Date(v) - Date.now()", when.input_value()) > 86_000_000
    when.fill("2020-01-01T10:00")
    expect(box).to_contain_text("That time is over already.")
    expect(make).to_be_disabled()
    ahead = page.evaluate("new Date().getFullYear() + 2")
    when.fill(f"{ahead}-03-04T17:45")
    page.screenshot(path=SHOTS / "share-until.png")
    make.click()
    row = box.get_by_role("list", name="Links").locator("li")
    expect(row).to_contain_text(f"{ahead}")
    kept = lambda: client.call("GET", "/api/links")["links"][0]["expires_at"]
    assert kept() == page.evaluate("(v) => new Date(v).getTime()", f"{ahead}-03-04T17:45")
    row.get_by_role("button", name="Change when it stops working").click()
    expect(row.get_by_label("Date and time it stops working")).to_have_value(f"{ahead}-03-04T17:45")
    row.get_by_label("Date and time it stops working").fill(f"{ahead}-03-05T08:30")
    page.screenshot(path=SHOTS / "share-until-change.png")
    row.get_by_role("button", name="Save").click()
    expect(row.locator(".link-end")).to_have_count(0)
    assert kept() == page.evaluate("(v) => new Date(v).getTime()", f"{ahead}-03-05T08:30")
    row.get_by_role("button", name="Change when it stops working").click()
    row.get_by_label("It stops working", exact=True).select_option("Never")
    row.get_by_role("button", name="Save").click()
    expect(row.locator(".link-end")).to_have_count(0)
    assert kept() is None


def test_a_shared_chat(page, client, tmp_path):
    chat = prepared(page, client, tmp_path, f"Here:\n\n```openui\n{BLOCK}\n```\n\n{CLOCK}")
    page.set_viewport_size({"width": 1500, "height": 1100})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “The lamps”")
    expect(box).to_contain_text("There is no link to this chat yet.")
    box.get_by_role("button", name="Add a new one").click()
    box.get_by_role("switch", name="Ask for a password").click()
    box.get_by_label("Password of the link").fill("tell nobody")
    box.get_by_role("group", name="Tool calls", exact=True).get_by_role("radio", name="Names").click()
    box.get_by_label("Raw data").click()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-link.png")
    box.get_by_role("button", name="Make a link").click()
    expect(box.get_by_role("status")).to_contain_text("copied")
    page.screenshot(path=SHOTS / "share-made.png")
    address = page.evaluate("navigator.clipboard.readText()")
    visitor(client, "Bob")  # From now on others have to sign in, but not for this.
    page.context.clear_cookies()
    page.goto(address)
    page.get_by_label("Password of the link").fill("tell nobody")
    page.screenshot(path=SHOTS / "share-password.png")
    page.get_by_role("button", name="Open").click()
    looks_right(page)
    assert "SECRET-RESULT" not in page.content()
    page.get_by_role("button", name="Raw data").last.click()
    expect(page.locator(".raw-data")).to_contain_text("html-live")
    page.locator("main").last.evaluate("(e) => e.scrollTo(0, 0)")
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "share-page.png")
    page.get_by_role("button", name="Dark").click()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-page-dark.png")
    page.goto(f"{client.base}/s/nothing")
    expect(page.get_by_role("alert")).to_contain_text("nothing at this address")
    page.problems[:] = [p for p in page.problems if "404" not in p]


def test_an_encrypted_chat_is_opened_in_the_browser(page, client, tmp_path):
    """With every kind of place a picture can stand in, and without the password or anything readable going over the wire."""
    chat = prepared(page, client, tmp_path, "x")
    url = next(p["url"] for p in client.state(chat)["messages"][0]["parts"] if p["type"] == "image")
    block = f'root = Card([one])\none = ImageBlock("{url}", "In a block")'
    change(
        tmp_path,
        client.state(chat)["chat"]["active_leaf_id"],
        [
            {
                "type": "text",
                "text": f"SECRET-WORD\n\n![In the text]({url})\n\n```openui\n{block}\n```\n"
                + "\n\nlong" * 120
                + f"\n\n![Far below]({url})",
            }
        ],
    )
    token = client.call(
        "POST", "/api/links", {"kind": "chat", "target": chat, "sealed": True, "password": "läuft nobody"}
    )["token"]
    visitor(client, "Bob")
    page.context.clear_cookies()
    sent, got = [], []
    page.on("request", lambda r: sent.append(f"{r.url} {r.post_data}"))
    page.on("response", lambda r: "/api/s/" in r.url and got.append(r))
    page.goto(f"{client.base}/s/{token}")
    expect(page.locator(".unlock")).to_contain_text("not sent anywhere")
    page.get_by_label("Password of the link").fill("wrong one")
    page.get_by_role("button", name="Open").click()
    expect(page.get_by_role("alert")).to_contain_text("not the password")
    page.get_by_label("Password of the link").fill("läuft nobody")
    page.screenshot(path=SHOTS / "share-sealed-password.png")
    page.get_by_role("button", name="Open").click()
    expect(page.get_by_role("heading", name="The lamps")).to_be_visible()
    real = "async (e) => { await e.decode(); return [e.src.slice(0, 22), e.naturalWidth]; }"
    for img in (
        page.locator(".attachments img"),
        page.get_by_alt_text("In the text"),
        page.locator(".openui-block img").first,
    ):
        expect(img).to_have_attribute("src", re.compile("^data:image/png;base64,"))
        assert img.evaluate(real) == ["data:image/png;base64,", 120]
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-sealed.png")
    page.get_by_alt_text("In the text").click()
    shown = page.locator("dialog[open] img").first
    expect(shown).to_have_attribute("src", re.compile("^data:image/png;base64,"))
    page.keyboard.press("Escape")
    page.get_by_alt_text("Far below").scroll_into_view_if_needed()
    expect(page.get_by_alt_text("Far below")).to_have_attribute("src", re.compile("^data:image/png;base64,"))
    assert sum("/sealed/" in s for s in sent) == 1  # One file, however often it stands there.
    assert not any("nobody" in s or "l%C3%A4uft" in s or "/api/media/" in s for s in sent)
    assert not any(b"SECRET-WORD" in r.body() or b"PNG" in r.body() for r in got)
    # In this tab it stays open. Another one asks again.
    page.reload()
    expect(page.get_by_text("SECRET-WORD")).to_be_visible()
    other = page.context.new_page()
    other.goto(f"{client.base}/s/{token}")
    expect(other.get_by_label("Password of the link")).to_be_visible()
    other.close()
    page.problems[:] = [p for p in page.problems if "403" not in p]


def test_a_random_password_and_a_link_that_has_it(page, client, tmp_path):
    chat = prepared(page, client, tmp_path, "The answer.")
    page.set_viewport_size({"width": 1500, "height": 1100})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “The lamps”")
    links, clip = [], lambda: page.evaluate("navigator.clipboard.readText()")  # noqa: E731
    for sealed in (False, True):
        box.get_by_role("button", name="Add a new one").click()
        for name in ("Ask for a password", *(["Encrypt the shared copy"] if sealed else [])):
            if not box.get_by_role("switch", name=name).is_checked():
                box.get_by_role("switch", name=name).click()
        field = box.get_by_label("Password of the link", exact=True)
        box.get_by_role("button", name="Random").click()
        password = field.input_value()
        assert re.fullmatch(r"([a-z2-9]{4}-){4}[a-z2-9]{4}", password) and field.get_attribute("type") == "text"
        page.screenshot(path=SHOTS / "share-random.png")
        box.get_by_role("button", name="Make a link").click()
        row = box.get_by_role("list", name="Links").locator("li").filter(has_text=password)
        row.get_by_role("button", name="Copy password").click()
        expect(row.get_by_role("button", name="Copied")).to_be_visible()
        assert clip() == password
        expect(row.get_by_role("button", name="Copy password")).to_be_visible()  # Else both say "Copied".
        row.get_by_role("button", name="Copy link with password").click()
        expect(row.get_by_role("button", name="Copied")).to_be_visible()
        links.append((clip(), password))
    page.screenshot(path=SHOTS / "share-with-password.png")
    assert not any(p in str(client.call("GET", "/api/links")) for _, p in links)
    visitor(client, "Bob")
    page.goto("about:blank")  # First, else the page of the app still asks for something, and is refused.
    page.context.clear_cookies()
    sent = []
    page.on("request", lambda r: sent.append((r.method, r.url, r.post_data or "")))
    for (address, password), sealed in zip(links, (False, True)):
        assert address.endswith(f"#key={password}")
        page.goto("about:blank")
        page.goto(address)
        expect(page.get_by_role("heading", name="The lamps")).to_be_visible()
        assert page.url == address.split("#")[0] and password not in page.evaluate(
            "JSON.stringify({...sessionStorage, ...localStorage}) + document.cookie"
        )
        assert not any(password in url for _, url, _ in sent)
        assert any(password in body for _, _, body in sent) is not sealed  # An encrypted one does not send it at all.
        sent.clear()
    # One that is wrong asks.
    page.context.clear_cookies()
    page.goto("about:blank")
    page.goto(links[0][0] + "x")
    expect(page.get_by_role("alert")).to_contain_text("not the password")
    assert "#" not in page.url
    # The right one, into the page that is open already.
    page.evaluate("(a) => { location.href = a; }", links[0][0])
    expect(page.get_by_role("heading", name="The lamps")).to_be_visible()
    page.problems[:] = [p for p in page.problems if "403" not in p]


def test_one_summary_and_an_encrypted_copy(page, client, tmp_path):
    chat = prepared(page, client, tmp_path, "The answer.")
    page.set_viewport_size({"width": 1500, "height": 1300})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “The lamps”")
    box.get_by_role("button", name="Add a new one").click()
    seen = box.get_by_role("region", name="Preview")
    expect(seen.locator(".steps-title")).to_contain_text("Looked at the plan.")
    expect(seen.locator(".attachments img")).to_be_visible()
    seen.locator(".steps-title").click()
    expect(seen.get_by_role("region", name="Thinking")).to_be_visible()
    box.get_by_role("switch", name="Ask for a password").click()
    box.get_by_role("switch", name="Encrypt the shared copy").click()
    pick = lambda group, name: (
        box.get_by_role("group", name=group, exact=True).get_by_role("radio", name=name, exact=True).click()
    )  # noqa: E731
    pick("Thinking", "Summary")
    expect(seen.locator(".worked-line")).to_contain_text("SECRET-GIST")
    expect(box).to_contain_text("The gist, without the rambling.")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-preview.png")
    pick("Thinking", "None")
    expect(seen.locator(".worked-line")).to_have_count(0)
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "share-tiers.png")
    pick("A batch", "Summary only")
    expect(box.get_by_role("group", name="Thinking", exact=True)).to_have_count(0)
    expect(seen.locator(".steps-title")).to_have_count(0)
    expect(seen.locator(".worked-line")).to_have_text("WorkedLooked at the plan.")
    box.get_by_label("Password of the link").fill("tell")
    expect(box.get_by_role("button", name="Make a link")).to_be_disabled()
    box.get_by_label("Password of the link").fill("tell nobody")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-encrypted.png")
    box.get_by_role("button", name="Make a link").click()
    expect(box.get_by_role("list", name="Links")).to_contain_text("with a password, encrypted, 2 messages")
    page.goto(page.evaluate("navigator.clipboard.readText()"))
    page.get_by_label("Password of the link").fill("tell nobody")
    page.get_by_role("button", name="Open").click()

    def one_line():
        reply = page.locator("article").last
        expect(reply.locator(".worked-line")).to_have_text("WorkedLooked at the plan.")
        expect(reply.get_by_text("The answer.")).to_be_visible()
        assert reply.locator("[aria-expanded], .thinking, .tool-card, .steps").count() == 0  # Nothing in it opens.
        assert "SECRET" not in reply.inner_html()

    one_line()
    page.screenshot(path=SHOTS / "share-one-summary.png")
    out = tmp_path / "copy.html"
    out.write_text(client.http.post(f"/api/chats/{chat}/copy.html", json={"options": {"line": True}}).text, "utf-8")
    page.goto(out.as_uri())
    one_line()
    # What was thought, as one sentence each, one by one or in a batch that opens.
    for work in ("each", "batched"):
        out.write_text(
            client.http.post(
                f"/api/chats/{chat}/copy.html",
                json={"options": {"work": work, "thinking": "summary", "tools": "summaries"}},
            ).text,
            "utf-8",
        )
        page.goto(out.as_uri())
        reply = page.locator("article").last
        if work == "batched":
            expect(reply.locator(".steps-title")).to_contain_text("Looked at the plan.")
            expect(reply.locator(".worked-line")).to_have_count(0)
            reply.locator(".steps-title").click()
        expect(reply.locator(".steps-title")).to_have_count(1 if work == "batched" else 0)
        expect(reply.locator(".worked-line")).to_have_text("Thought for 2.0 secondsSECRET-GIST")
        assert "SECRET-THOUGHT" not in page.content()
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "share-batch-open.png")
    page.outside[:] = [u for u in page.outside if not u.startswith("file:")]


def test_the_exported_file_needs_nothing_else(page, client, tmp_path):
    chat = prepared(page, client, tmp_path, f"Here:\n\n```openui\n{BLOCK}\n```\n\n{CLOCK}\n\n```python\nprint(1)\n```")
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    page.get_by_role("tab", name="HTML or PDF").click()
    page.wait_for_timeout(200)
    page.screenshot(path=SHOTS / "share-file.png")
    with page.expect_download() as got:
        page.get_by_role("button", name="Export as HTML").click()
    assert got.value.suggested_filename == "The lamps.html"
    file = tmp_path / "out.html"
    got.value.save_as(file)
    with page.expect_download(timeout=60_000) as got:
        page.get_by_role("button", name="Export as PDF").click()
    got.value.save_as(SHOTS / "export.pdf")
    from pypdf import PdfReader

    text = " ".join("\n".join(p.extract_text() for p in PdfReader(SHOTS / "export.pdf").pages).split())
    assert "Red Blue" in text and "Polygon" in text  # Not one above the other: the chart knows its width.
    client.served.stop()  # It works by itself.
    page.outside.clear()
    page.goto(file.as_uri())
    looks_right(page)
    page.wait_for_timeout(500)
    page.screenshot(path=SHOTS / "export-html.png")
    page.goto(f"{file.as_uri()}#print")
    page.reload()
    expect(page.get_by_text("SECRET-RESULT")).to_be_visible()
    page.problems[:] = [p for p in page.problems if "net::ERR_" not in p]
    page.wait_for_timeout(300)
    assert not [u for u in page.outside if not u.startswith(("file:", "about:"))], page.outside
    page.outside.clear()


def test_a_live_view_in_the_panel_and_in_a_tab(page, client):
    page.set_viewport_size({"width": 1700, "height": 1000})
    frame = show(page, client, CLOCK)
    expect(frame.locator("#o")).to_have_text("6")
    block = last(page).locator(".live-block")
    block.hover()
    page.screenshot(path=SHOTS / "live-buttons.png")
    block.get_by_role("button", name="Open in side panel").click()
    panel = page.get_by_role("complementary", name="Side panel")
    expect(panel.frame_locator("iframe.live-view").locator("#o")).to_have_text("6")
    assert panel.locator("iframe").evaluate("e => e.clientHeight") > 600
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "live-panel.png")
    last(page).get_by_role("button", name="Bring it back").click()
    title = page.locator(".topbar h1").inner_text()
    block.hover()
    with page.context.expect_page() as opened:
        block.get_by_role("button", name="Open in a new tab").click()
    tab = opened.value
    expect(tab.get_by_role("heading", name=title)).to_be_visible()
    inside = tab.frame_locator("iframe.live-view")
    expect(inside.locator("#o")).to_have_text("6")
    tab.wait_for_timeout(300)
    tab.screenshot(path=SHOTS / "live-tab.png")
    # What it sends goes to the chat.
    inside.get_by_role("button", name="Send it").click()
    expect(page.locator("article.user").last).to_contain_text("I chose 6")
    finished(page, "I chose 6")
    tab.get_by_role("button", name="Hide this bar").click()
    expect(tab.locator("header")).to_have_count(0)
    assert tab.locator("iframe").evaluate("e => e.clientHeight === innerHeight")
    tab.reload()
    with tab.expect_event("close"):
        tab.get_by_role("button", name="Go back to chat").click()


def test_a_link_for_the_whole_internet(page, client, app, cloudflared, tmp_path):  # noqa: F811
    """The page works with only what the listener for shared links gives out."""
    chat = prepared(page, client, tmp_path, f"Here:\n\n```openui\n{BLOCK}\n```\n\n{CLOCK}")
    page.set_viewport_size({"width": 1400, "height": 1000})
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    box = page.get_by_role("dialog", name="Share “The lamps”")
    box.get_by_role("button", name="Add a new one").click()
    box.get_by_role("button", name="Make a link").click()
    box.get_by_role("button", name="Open it to the internet for a while").click()
    ask = page.get_by_role("dialog", name="Open this link to the internet?")
    expect(ask).to_contain_text("without a password")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "public-ask.png")
    ask.get_by_role("button", name="Open it").click()
    expect(box.locator(".public-link a")).to_contain_text(HOST)
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "public-link.png")
    door = app.state.api.public

    async def not_here(host):
        return False

    known, door.found_here = door.found_here, not_here
    box.get_by_role("button", name="New address").click()
    page.get_by_role("dialog", name="Get a new address?").get_by_role("button", name="New address").click()
    expect(box.locator(".public-link small")).to_contain_text("This works for others")
    page.wait_for_timeout(300)
    page.screenshot(path=SHOTS / "public-trouble.png")
    door.found_here = known
    address = box.locator(".public-link a").get_attribute("href")

    web, asked = outside(app), []

    def through(route):
        request = route.request
        asked.append(request.url.removeprefix(f"https://{HOST}"))
        answer = web.request(
            request.method,
            asked[-1],
            content=request.post_data,
            headers={k: v for k, v in request.headers.items() if k in ("origin", "content-type", "accept")},
        )
        route.fulfill(
            status=answer.status_code,
            body=answer.content,
            headers={
                k: v
                for k, v in answer.headers.items()
                if k not in ("content-encoding", "content-length", "transfer-encoding")
            },
        )

    page.route(f"https://{HOST}/**", through)
    page.goto(address)
    looks_right(page)
    page.screenshot(path=SHOTS / "public-page.png")
    assert not [a for a in asked if a.startswith("/api/") and not a.startswith("/api/s/")], asked
    page.goto(f"{client.base}/#/chat/{chat}")
    page.get_by_role("button", name="Share this chat").click()
    stop = box.locator(".public-link").get_by_role("button", name="Stop")
    ask = page.get_by_role("dialog", name="Close this address?")
    stop.click()
    ask.get_by_role("button", name="Cancel").click()
    expect(box.locator(".public-link")).to_have_count(1)
    stop.click()
    ask.get_by_role("button", name="Close it").click()
    expect(box.locator(".public-link")).to_have_count(0)
    assert not app.state.api.public.door
    box.get_by_role("button", name="Take the link back").click()
    page.get_by_role("dialog", name="Take this link back?").get_by_role("button", name="Cancel").click()
    expect(box.get_by_role("list", name="Links").get_by_role("listitem")).to_have_count(1)
    web.close()
    assert all(HOST in url for url in page.outside)
    page.outside.clear()  # Answered here. Nothing went out.
