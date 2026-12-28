"""Pictures in the terminal: how they are drawn, where they stand and what may be loaded."""

from __future__ import annotations

import asyncio
import base64
import io
import re

import pytest
from PIL import Image, ImageChops, ImageStat
from textual.strip import Strip

from tui import sixel, terminal
from tui.box import Box
from tui.parts import Log
from tui.pictures import Look, Picture, Piece, blocks, framed, of_message, opened, shape, with_kitty, with_sixel
from tui.themes import GROUPS, THEMES, colours, tone
from tui.viewer import Viewer
from tui.windows import Bar, split

from .test_compress import attach
from .test_compress import drawn as soft
from .test_tui import ROOT, Screen, home, play  # noqa: F401


def drawing(w: int = 300, h: int = 200, kind: str = "PNG") -> bytes:
    across, down = Image.linear_gradient("L").rotate(90).resize((w, h)), Image.linear_gradient("L").resize((w, h))
    out = io.BytesIO()
    Image.merge("RGB", (across, down, Image.new("L", (w, h), 90))).save(out, kind)
    return out.getvalue()


def read_sixel(said: str) -> Image.Image:
    """What a terminal does with it."""
    body = re.fullmatch(r"\x1bP0;1;0q(.*)\x1b\\", said, re.S)[1]
    wide, high = map(int, re.match(r'"1;1;(\d+);(\d+)', body).groups())
    out, colours_, now, x, y = Image.new("RGB", (wide, high), "magenta"), {}, 0, 0, 0
    for m in re.finditer(r"#(\d+);2;(\d+);(\d+);(\d+)|#(\d+)|!(\d+)(.)|([$-])|([?-~])", body[body.index("#") :]):
        if m[1]:
            colours_[int(m[1])] = tuple(round(int(v) * 2.55) for v in m.group(2, 3, 4))
        elif m[5]:
            now = int(m[5])
        elif m[8]:
            x, y = 0, y + 6 * (m[8] == "-")
        else:
            for _ in range(int(m[6] or 1)):
                for bit in range(6):
                    if (ord(m[7] or m[9]) - 63) >> bit & 1:
                        assert y + bit < high, "it would push the screen up"
                        out.putpixel((x, y + bit), colours_[now])
                x += 1
    return out


def test_sixel_is_the_picture():
    seen = Image.open(io.BytesIO(drawing(200, 100)))
    lines = sixel.lines(seen, 20)
    again = Image.new("RGB", seen.size)
    for n, line in enumerate(lines):
        again.paste(read_sixel(line), (0, n * 20))
    assert len(lines) == 5 and max(ImageStat.Stat(ImageChops.difference(seen, again)).mean) < 8


def test_a_covered_picture_is_never_drawn_in_part():
    seen = Image.open(io.BytesIO(drawing(200, 100)))
    plain, healed = blocks(seen, 20, 5), []
    for fine in (with_sixel(seen, plain, (10, 20), "#000000", lambda: healed.append(1)), with_kitty(0x123456, plain)):
        assert all(isinstance(line, Piece) and line.cell_length == 20 for line in fine)
        line = fine[2]
        assert line.crop(0, 20) is line and line.divide([20])[0] is line
        for part in (line.crop(0, 7), line.crop(5), *line.divide([4, 20])):
            assert (
                not isinstance(part, Piece)
                and "\x1bP" not in "".join(s.text for s in part)
                and "\U0010eeee" not in "".join(s.text for s in part)
            )
        assert Strip.join([Strip.blank(3), line]).cell_length == 23
    assert healed


def test_the_shape_of_a_picture():
    assert shape((1024, 1024), (10, 20), 100, 14) == (28, 14) and shape((1024, 1024), (10, 20), 20, 14) == (20, 10)
    assert shape((16, 16), (10, 20), 100, 14) == (2, 1) and shape((4000, 10), (10, 20), 80, 14) == (80, 1)
    assert shape((1000, 1000), (10, 20), 100, 10, wider=1.25) == (25, 10)  # For letters that are 40 to 100.
    red = Image.new("RGB", (100, 100), "red")
    red.paste("blue", (50, 0, 100, 100))
    whole = framed(red, Look(40, 10), (10, 20), "#010203")
    assert (
        whole.size == (400, 200) and whole.getpixel((2, 2)) == (1, 2, 3) and whole.getpixel((180, 100)) == (255, 0, 0)
    )
    assert framed(red, Look(10, 5, 3.0, 4.0, 1.0, 0.5), (10, 20), "#010203").getcolors() == [(10000, (0, 0, 255))]


@pytest.mark.parametrize("data", [b"", b"<svg/>", drawing()[:200], b"\x89PNG\r\n\x1a\n" + b"\0" * 60])
def test_what_is_no_picture(data):
    with pytest.raises(Exception, match="cannot be shown"):
        opened(data)


def test_what_the_terminal_says():
    said = "\x1b[6;18;9t\x1b[?61;4;6;7;14;21;22;23;24;28;32;42;52c"
    assert (
        terminal.read(said, {}) == ("sixel", (9, 18))
        and terminal.read("\x1b[?61;6;7c", {}) == ("blocks", (10, 20))
        and terminal.read("", {}) == ("blocks", (10, 20))
    )
    assert terminal.read("\x1b[?64;44c", {})[0] == "blocks"  # 44 is something else.
    assert (
        terminal.read(said, {"TERM": "xterm-kitty"})[0] == "kitty"
        and terminal.read(said, {"TERM": "xterm-kitty", "TMUX": "1"})[0] == "sixel"
    )


def with_pictures(client, sizes=((300, 200), (200, 300), (120, 120))) -> str:
    chat = client.new_chat(title="Here")
    files = []
    for n, (w, h) in enumerate(sizes):
        files.append(
            client.call(
                "POST", "/api/attachments", {"name": f"p{n}.png", "data": base64.b64encode(drawing(w, h)).decode()}
            )
        )
    client.send(chat, "look at these", attachments=files)
    return chat


async def drawn(s: Screen, count: int) -> list[Picture]:
    await s.until(
        lambda: len(found := list(s.app.main.query(Picture))) == count and all(p.last and not p.waits for p in found),
        "the pictures",
    )
    return list(s.app.main.query(Picture))


def test_pictures_stand_side_by_side_and_open(client, tmp_path, monkeypatch):
    chat = with_pictures(client)
    monkeypatch.chdir(tmp_path)

    async def story(s: Screen):
        found = await drawn(s, 3)
        s.app.pictures.can = "sixel"
        await s.pilot.pause(0.3)
        assert len({p.region.y for p in found}) == 1 and [p.region.width for p in found] == [30, 19, 12], [
            p.region for p in found
        ]
        assert len(s.app.pictures.drawn) <= 6  # Once as blocks and once as Sixel.
        gallery = found[0].parent
        assert gallery.region.bottom == max(p.region.bottom for p in found)  # Nothing empty below them.
        assert "#img:1" in s.text() and "#img:3" in s.text() and "p0.png" not in s.text()
        await s.pilot.resize_terminal(50, 36)
        await s.pilot.pause(0.5)
        # No room beside one another.
        assert found[1].region.y > found[0].region.y or found[2].region.y > found[0].region.y
        assert all(p.region.right <= 50 for p in found)
        await s.pilot.resize_terminal(120, 36)
        await s.pilot.pause(0.3)
        await s.pilot.click(found[1], offset=(2, 6))
        await s.until(lambda: isinstance(s.app.screen, Viewer) and s.app.screen.picture.last, "the large one")
        view = s.app.screen
        await s.shows("2 of 3")
        await s.shows("200 × 300")
        await s.press("right")
        await s.shows("3 of 3")
        await s.press("right", "plus", "plus")
        await s.shows("2×")
        x = view.picture.view.x
        await s.press("right")
        assert view.at == 0 and view.picture.view.x > x  # Zoomed in, it moves the picture.
        await s.press("0")
        assert view.picture.view.zoom == 1
        await s.press("s")
        await s.shows("Save it as")
        await s.press("enter")
        await s.until(lambda: list(tmp_path.glob("*.png")), "the file")
        assert Image.open(next(tmp_path.glob("*.png"))).size == (300, 200)
        await s.press("s")
        await s.shows("Save it as")
        await s.press("enter")
        await s.shows("There is a file with this name already")
        await s.press("escape", "n")
        await s.until(lambda: not isinstance(s.app.screen, Viewer), "the chat")
        assert s.app.query_one(Box).text == "#img:1 "

    play(client, story, chat=chat)


def test_a_short_chat_stays_at_the_top(client):
    chat = with_pictures(client, ((300, 60),) * 4)

    async def story(s: Screen):
        found = await drawn(s, 4)
        await s.pilot.pause(0.5)
        log = s.app.query_one(Log)
        assert not log.max_scroll_y and log.views[0].region.y == log.region.y + 1, (
            log.views[0].region,
            found[0].region,
            log.region,
        )

    play(client, story, (120, 46), chat=chat)


def test_every_size_of_the_window(client):
    chat = with_pictures(client)

    async def story(s: Screen):
        s.app.pictures.can = "sixel"
        await drawn(s, 3)
        for width, height in ((200, 60), (80, 24), (40, 12), (20, 6), (120, 36)):
            await s.pilot.resize_terminal(width, height)
            await s.pilot.pause(0.2)
            for p in s.app.main.query(Picture):
                assert p.region.width <= width and p.region.height <= max(4, height * 2 // 3 + 1), (
                    width,
                    height,
                    p.region,
                )
            s.app.show_pictures()
            await s.pilot.pause(0.2)
            view = s.app.screen
            # The last line stays free, or Sixel pushes the screen up.
            assert view.picture.region.bottom < height and view.picture.region.right <= width
            await s.press("escape")

    play(client, story, chat=chat)


def test_the_chat_stays_at_its_end_while_pictures_come(client):
    chat = with_pictures(client)

    async def story(s: Screen):
        found, log = await drawn(s, 3), s.app.query_one(Log)
        await s.pilot.pause(0.3)
        assert log.follows
        urls = [p.shown.url for p in found]
        s.app.pictures.forget()  # So that their size is not known.
        s.app.chat.path[-1]["extras"] = [
            {
                "id": str(n),
                "title": "Made",
                "label": "Fox",
                "status": "done",
                "tag": f"x:fox-{n}",
                "note": "",
                "data": {},
                "images": [u],
            }
            for n, u in enumerate(urls * 3)
        ]
        s.app.dirty.add(s.app.chat.path[-1]["id"])
        s.app.redraw.set()
        await s.until(lambda: len(s.app.main.query(Picture)) == 12, "more pictures")
        await s.pilot.pause(1.5)
        assert log.follows and log.max_scroll_y > 0, (log.scroll_y, log.max_scroll_y)
        log.page(-1)
        log.page(-1)
        await s.pilot.pause(1)
        top = log.scroll_y
        await s.pilot.pause(1)
        assert log.scroll_y == top and not log.follows

    play(client, story, chat=chat)


def test_only_pictures_of_the_server_are_loaded(client):
    chat = with_pictures(client, ((100, 100),))

    async def story(s: Screen):
        await drawn(s, 1)
        asked = []
        real = s.app.client.picture

        async def picture(url: str) -> bytes:
            asked.append(url)
            return await real(url)

        s.app.client.picture = picture
        m = s.app.chat.path[-1]
        gone = "/api/media/" + "0" * 32 + ".png"
        m["extras"] = [
            {
                "id": "a",
                "title": "Made",
                "label": "Fox",
                "status": "done",
                "tag": "x:fox-1",
                "note": "",
                "data": {"Seed": 7},
                "images": ["https://example.com/a.png", "//evil/x.png", "/api/me", "/api/media/../me", gone],
            }
        ]
        assert (
            [p.url for p in of_message(m)] == [gone]
            and of_message(m)[0].tag == "x:fox-1.5"
            and "Seed 7" in of_message(m)[0].about
        )
        s.app.dirty.add(s.app.chat.path[-1]["id"])
        s.app.redraw.set()
        await s.shows("It is not there any more.")
        assert asked == [gone]
        m["extras"] = []
        s.app.dirty.add(s.app.chat.path[-1]["id"])
        s.app.redraw.set()
        await s.until(lambda: len(s.app.main.query(Picture)) == 1, "only the first one")

    play(client, story, chat=chat)


def test_names_in_place_of_pictures(client):
    chat = with_pictures(client)

    async def story(s: Screen):
        await drawn(s, 3)
        s.app.options.set("pictures", "names")
        s.app.fresh = True
        s.app.redraw.set()
        await s.shows("p0.png")
        assert not s.app.main.query(Picture)
        s.app.pictures.forget()
        assert not s.app.pictures.files and not s.app.pictures.drawn and not s.app.pictures.large

    play(client, story, chat=chat)


# --- what fills the context ---


def test_the_bar_has_the_colours_of_the_page():
    source = (ROOT / "web/src/ContextBreakdown.tsx").read_text("utf-8")
    assert re.findall(r'"([^"]*)"', re.search(r"const NAMES = \[(.*?)\]", source)[1]) == GROUPS
    for id in THEMES:
        c = colours(id, True)
        assert tone("Your messages", c) == c["accent"] and tone("Replies", c) == c["f"] and tone("Images", c) == c["k"]
        assert tone("Visual instructions", c) != tone("Your messages", c) != c["bg"]


def test_the_line_is_shared_out():
    assert (
        split([50, 50], 10) == [5, 5]
        and split([1, 9999], 10) == [1, 9]
        and sum(split([3, 3, 3, 1], 100)) == 100
        and split([], 10) == []
    )


def test_the_bar(client):
    chat = client.new_chat(title="Here")
    client.send(chat, "hello")

    async def story(s: Screen):
        await s.until(lambda: s.app.chat.path, "the chat")
        await s.say("/context")
        await s.shows("What the model sees")
        await s.shows("Kept for the reply")
        for width, height in ((120, 40), (60, 24), (30, 14)):
            await s.pilot.resize_terminal(width, height)
            await s.pilot.pause(0.2)
            bar = s.app.screen.query_one(Bar)
            assert bar.region.width and bar.region.right <= width
        await asyncio.sleep(0)

    play(client, story, chat=chat)


def test_a_compressed_picture_is_saved_as_what_it_is(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    client.call("PATCH", "/api/servers/library", {"enabled": True})
    part, chat = attach(client, "fox.png", soft()), client.new_chat()
    client.send(chat, "look", attachments=[part])
    client.call("POST", f"{part['url']}/compress")

    async def story(s: Screen):
        await drawn(s, 1)
        await s.press("ctrl+x", "i")
        await s.until(lambda: isinstance(s.app.screen, Viewer) and s.app.screen.picture.last, "the large one")
        await s.press("s")
        await s.shows("Save it as")
        await s.press("enter")
        await s.until(lambda: list(tmp_path.glob("*.jpg")), "a JPG")
        assert Image.open(next(tmp_path.glob("*.jpg"))).format == "JPEG" and not list(tmp_path.glob("*.png"))

    play(client, story, chat=chat)
