"""Pictures that move, in the terminal. All of them are drawn here."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from tui.moving import Film, moves
from tui.pictures import Look, Picture
from tui.viewer import Viewer
from tui.windows import Menu

from .test_plugins import reply_with
from .test_tui import Screen, home, play  # noqa: F401
from .test_tui_pictures import drawing, read_sixel

COLOURS = ("#c02020", "#20a040", "#2040c0", "#c0a020")


def moving(kind: str = "GIF", lasts: int = 60, frames: int = 4, **more) -> bytes:
    """Its lower half has another colour in each frame, its upper half stays."""
    all = []
    for n in range(frames):
        im = Image.new("RGB", (200, 160), "#101010")
        ImageDraw.Draw(im).rectangle((0, 80, 200, 160), fill=COLOURS[n % 4])
        all.append(im)
    out = io.BytesIO()
    all[0].save(out, kind, save_all=True, append_images=all[1:], duration=lasts, **more)
    return out.getvalue()


def shown(p: Picture) -> str:
    """The colour in its lower half on the screen."""
    if p.shot[0][2] != "sixel":
        return ""
    line = p.shot[1].fine[len(p.shot[1].fine) * 3 // 4]
    r, g, b = read_sixel(
        "\x1bP" + "".join(x.text for x in line).split("\x1bP", 1)[1].split("\x1b\\")[0] + "\x1b\\"
    ).getpixel((p.size.width * 5, 10))
    return min(COLOURS, key=lambda c: sum(abs(int(c[i : i + 2], 16) - v) for i, v in ((1, r), (3, g), (5, b))))


def with_moving(client, folder: Path, *files: bytes, after: str = "") -> str:
    """In a visual reply, from a folder that the user allowed. Nothing that moves can be attached."""
    client.call("PATCH", "/api/admin/settings", {"image_folders": [str(folder)]})
    for n, f in enumerate(files):
        (folder / f"a file {n}.gif").write_bytes(f)
    all = ", ".join(json.dumps((folder / f"a file {n}.gif").as_uri()) for n in range(len(files)))
    chat, _ = reply_with(
        client,
        "```openui\nroot = Card([g])\ng = ImageGallery(["
        + ", ".join(f'{{src: {src}, alt: "Number {n}"}}' for n, src in enumerate(all.split(", ")))
        + "])\n```\n\n"
        + after,
    )
    return chat


async def ready(s: Screen, count: int = 1) -> list[Picture]:
    s.app.pictures.can = "sixel"
    await s.until(
        lambda: (
            len(found := list(s.app.main.query(Picture))) == count
            and all(p.last and not p.waits and (not p.shot or p.shot[0][2] == "sixel") for p in found)
        ),
        "the pictures",
    )
    return list(s.app.main.query(Picture))


def test_what_moves():
    assert moves(moving()) and moves(moving("WEBP")) and moves(moving("PNG"))
    assert not moves(drawing()) and not moves(moving(frames=1)) and not moves(b"nothing") and not moves(moving()[:40])


@pytest.mark.parametrize("way", ["sixel", "kitty", "blocks"])
def test_only_lines_that_change_are_others(way):
    film = Film(moving(lasts=70, loop=0), Look(20, 8), way, "#000000", (10, 20), 1.0, 77)
    a, b, again = film._make(0), film._make(1), film._make(0)
    assert again is a and film.count == 4 and film.rounds == 0 and a.lasts == 0.07
    if way == "sixel":
        said, over = a.fine[-1], a.fine[-1].over()
        assert over.cell_length == said.cell_length == 20 and over.plain is said.plain
        # All but the wiping.
        assert "".join(x.text for x in said).replace(" " * 20, "", 1) == "".join(x.text for x in over)
    same = [x is y for x, y in zip(a.fine, b.fine, strict=True)]
    assert same[0] and not same[-1] and bool(a.send) == (way == "kitty")
    assert Film(moving(lasts=0), Look(20, 8), way, "#000000", (10, 20), 1.0)._make(0).lasts == 0.1
    once = Film(moving(), Look(20, 8), way, "#000000", (10, 20), 1.0)
    assert once._make(0) and once.rounds == 1  # A GIF that does not say how often is shown once.
    assert once._make(9) is None and once._make(3)


def test_a_large_one_is_not_kept(monkeypatch):
    monkeypatch.setattr("tui.moving.KEEP_ONE", 3000)
    film = Film(moving(loop=0), Look(20, 8), "sixel", "#000000", (10, 20), 1.0)
    assert all(film._make(n) for n in (0, 1, 2, 3, 0, 1)) and not film.keeps and len(film.shots) == 0


def test_it_plays_and_stops_by_keyboard_and_by_mouse(client, tmp_path):
    chat = with_moving(client, tmp_path, moving(loop=0), drawing())

    async def story(s: Screen):
        one, still = await ready(s, 2)
        seen = set()
        await s.until(lambda: one.shot and not seen.add(shown(one)) and seen >= set(COLOURS), "all four")
        assert not still.shot and not still.playing
        await s.pilot.click(one, button=3, offset=(2, 1))
        await s.until(lambda: isinstance(s.app.screen, Menu), "the menu")
        await s.pilot.pause(0.6)
        held = one.shot
        await s.pilot.pause(0.4)
        assert one.shot is held  # Below a menu it rests.
        await s.press("p")
        await s.until(lambda: not one.playing, "the stop")
        held = one.shot
        await s.pilot.pause(0.4)
        assert one.shot is held
        await s.press("ctrl+x", "tab", "enter")
        await s.until(lambda: isinstance(s.app.screen, Viewer), "the large one")
        await s.press("home")
        large = s.app.screen.picture
        await s.shows("P play")
        await s.press("p")
        await s.shows("P stop")
        seen.clear()
        await s.until(lambda: large.shot and not seen.add(shown(large)) and seen >= set(COLOURS), "all four, large")
        await s.press("right")
        await s.pilot.pause(0.3)
        assert large.shown.name != one.shown.name and not large.shot  # The other one stands still.
        await s.press("left")
        await s.until(lambda: large.shot, "it again")
        await s.press("escape")
        held = one.shot
        await s.until(lambda: one.shot is not held, "the small one")

    play(client, story, chat=chat)


def test_off_and_only_once(client, tmp_path):
    chat = with_moving(client, tmp_path, moving())

    async def story(s: Screen):
        (one,) = await ready(s)
        await s.until(lambda: one.shot and not one.playing, "its end")
        assert shown(one) == COLOURS[3]  # It stays at its last one.
        await s.pilot.resize_terminal(66, 10)
        await s.until(lambda: one.shot[0][1].rows == one.size.height - 1 < 8, "the smaller one")
        await s.pilot.pause(0.2)
        assert shown(one) == COLOURS[3] and not one.playing  # The same frame in the other size.
        s.app.pictures.can = "blocks"
        one.refresh()
        await s.until(lambda: one.shot[0][2] == "blocks" and not one.playing, "blocks")
        s.app.pictures.films.chosen.clear()
        s.app.options.values["moving"] = False
        one.refresh()
        await s.pilot.pause(0.3)
        assert not one.playing
        one.turn()  # It can be played all the same.
        await s.until(lambda: one.playing, "the start")

    play(client, story, chat=chat)


def test_it_rests_out_of_sight_and_in_visual_replies(client, tmp_path):
    chat = with_moving(client, tmp_path, moving(loop=0), after="\n\n".join(f"line {n}" for n in range(70)))

    async def story(s: Screen):
        log = s.app.main.query_one("Log")
        log.scroll_home(animate=False)
        (one,) = await ready(s)
        await s.until(lambda: one.shot, "it")
        log.scroll_end(animate=False)
        await s.pilot.pause(0.6)
        held = one.shot
        await s.pilot.pause(0.4)
        assert one.shot is held
        log.scroll_home(animate=False)
        await s.until(lambda: one.shot is not held, "it again")

    play(client, story, chat=chat)
