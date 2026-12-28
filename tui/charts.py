"""Charts and tables in letters: numbers and a width in, lines out. No line is ever wider than the width."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from rich.cells import cell_len, set_cell_size
from textual.content import Content

NUMBER = re.compile(r"[\s$€£¥+\-–]*\d[\d\s.,]*(?:%|[a-z]{1,3}|[€£¥])?", re.I)
Series = list[tuple[str, list[float | None]]]


@dataclass
class Ink:
    """The colours of the theme, and whether the font has everything."""

    colours: list[str]
    fine: bool = True

    def of(self, n: int) -> str:
        return self.colours[n % len(self.colours)]


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.replace(",", "").strip().strip("%$€£¥ "))
        except ValueError:
            return None
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def said(value: float | None) -> str:
    if value is None:
        return ""
    if abs(value) >= 1e15 or 0 < abs(value) < 1e-4:
        return f"{value:.3g}"
    text = f"{value:,.4f}" if abs(value) < 1 else f"{value:,.2f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def cut(text: str, width: int) -> str:
    """Exactly this wide."""
    text = " ".join(text.split())
    return (
        set_cell_size(text, width)
        if cell_len(text) <= width
        else set_cell_size(text, max(0, width - 1)) + "…"
        if width > 1
        else set_cell_size(text, max(0, width))
    )


def right(text: str, width: int) -> str:
    return " " * max(0, width - cell_len(text)) + cut(text, min(width, cell_len(" ".join(text.split()))))


def wrap(text: str, width: int) -> list[str]:
    """Between words where it can be, and inside of one that is too long."""
    out = []
    for line in text.split("\n"):
        now = ""
        for word in line.split():
            if now and cell_len(now) + 1 + cell_len(word) <= width:
                now += " " + word
                continue
            if now:
                out.append(now)
            while cell_len(word) > width:
                n = max(1, next((i for i in range(len(word), 0, -1) if cell_len(word[:i]) <= width), 1))
                out.append(word[:n])
                word = word[n:]
            now = word
        out.append(now)
    return out or [""]


def legend(names: list[str], width: int, ink: Ink) -> list[Content]:
    out, now = [], Content("")
    for n, name in enumerate(names):
        one = Content.assemble(
            ("■ " if ink.fine else "# ", ink.of(n)), (cut(name, min(cell_len(name), max(4, width - 2))), "$muted")
        )
        if now.cell_length and now.cell_length + 3 + one.cell_length > width:
            out.append(now)
            now = Content("")
        now += (Content("   ") if now.cell_length else Content("")) + one
    return [*out, now] if now.cell_length else out


# --- axes ---------------------------------------------------------------------


def scale(low: float, high: float, wanted: int, at_nought: bool = True) -> tuple[float, float, float]:
    """Round numbers around these, and the step between them."""
    if at_nought:
        low, high = min(0.0, low), max(0.0, high)
    if high <= low:
        high = low + (abs(low) or 1)
    rough = (high - low) / max(1, wanted)
    tens = 10 ** math.floor(math.log10(rough))
    step = next((tens * n for n in (1, 2, 2.5, 5) if tens * n >= rough * 0.999), tens * 10)
    return math.floor(low / step + 1e-9) * step, math.ceil(high / step - 1e-9) * step, step


def _framed(
    rows: list[Content],
    low: float,
    high: float,
    step: float,
    names: list[tuple[str, int]],
    width: int,
    about: tuple[str, str],
    ink: Ink,
) -> list[Content]:
    """Numbers at the left, names below. `names` have the column their middle is at."""
    ticks, tall = {}, len(rows)
    for n in range(round((high - low) / step) + 1):
        value = low + n * step
        ticks.setdefault(tall - 1 - round((value - low) / (high - low) * (tall - 1)), said(value))
    wide = max(map(len, ticks.values()))
    bar, corner, dash = ("│", "└", "─") if ink.fine else ("|", "+", "-")
    out = [Content.styled(cut(about[1], width), "$muted")] if about[1] else []
    out += [Content.assemble((f"{ticks.get(n, ''):>{wide}} {bar}", "$muted"), row) for n, row in enumerate(rows)]
    plot = width - wide - 2
    out.append(Content.styled(f"{'':>{wide}} {corner}{dash * plot}", "$muted"))
    if names:
        line, end = "", 0
        room = max(3, min((b[1] - a[1] for a, b in zip(names, names[1:])), default=plot) - 1)
        every = 1
        while (
            every < len(names) and max(cell_len(n) for n, _ in names) > room * every + every - 1 and room * every < 12
        ):
            every += 1
        for name, middle in names[::every]:
            name = cut(name, min(cell_len(name), room * every + every - 1))
            start = max(end, min(plot - cell_len(name), middle - cell_len(name) // 2))
            if start + cell_len(name) <= plot:
                line += " " * (start - end) + name
                end = start + cell_len(name) + 1
                line += " "
        out.append(Content.styled(" " * (wide + 2) + line.rstrip(), "$muted"))
    if about[0]:
        out.append(Content.styled(" " * (wide + 2) + cut(about[0], min(cell_len(about[0]), plot)), "$muted"))
    return out


# --- bars ---------------------------------------------------------------------


def _bar(share: float, width: int, ink: Ink) -> str:
    """Lying, to an eighth of a letter."""
    if not ink.fine:
        return "#" * max(int(share > 0), round(share * width))
    eighths = max(int(share > 0), round(share * width * 8))
    return "█" * (eighths // 8) + (" ▏▎▍▌▋▊▉"[eighths % 8] if eighths % 8 else "")


def _line_of(values: list[float], total: float, width: int, ink: Ink, first: int = 0) -> Content:
    """Parts of a whole on one line. Every part that is there gets a letter."""
    ends, sum_ = [], 0.0
    for v in values:
        sum_ += v
        ends.append(round(sum_ / total * width) if total else 0)
    out, at = Content(""), 0
    for n, end in enumerate(ends):
        wide = max(end - at, 1 if values[n] > 0 and at < width else 0)
        out += Content.styled(("█" if ink.fine else "#") * wide, ink.of(first + n))
        at += wide
    return out


def lying(labels: list[str], series: Series, width: int, ink: Ink, stacked: bool = False) -> list[Content]:
    """Bars that lie, each with its number. They fit everywhere, also below nought."""
    every = [v for _, values in series for v in values if v is not None]
    if not every:
        return []
    if stacked and min(every) < 0:
        stacked = False
    sums = [
        sum(v for _, values in series if n < len(values) and (v := values[n]) is not None) for n in range(len(labels))
    ]
    low, high = (0.0, max(sums)) if stacked else (min(0.0, *every), max(0.0, *every))
    span = (high - low) or 1
    name = min(max(map(cell_len, labels), default=0), max(6, width // 3))
    count = max(len(said(v)) for v in (sums if stacked else every))
    room = max(3, width - name - count - 3)
    left = round(-low / span * room)
    out = []
    for n, label in enumerate(labels):
        head = Content.styled(cut(label, name) + "  ", "$ink")
        if stacked:
            out.append(
                head
                + _line_of([(values[n] or 0) if n < len(values) else 0 for _, values in series], high, room, ink)
                + Content.styled(f" {said(sums[n])}", "$muted")
            )
            continue
        if len(series) > 1 and n:
            out.append(Content(""))
        for k, (_, values) in enumerate(series):
            v = values[n] if n < len(values) else None
            if v is None:
                bar = Content.styled(" " * left + "–", "$muted")
            elif v < 0:
                wide = max(1, round(-v / span * room))
                bar = (
                    Content(" " * max(0, left - wide))
                    + Content.styled(("█" if ink.fine else "#") * min(wide, left or 1), ink.of(k))
                    + Content.styled(f" {said(v)}", "$muted")
                )
            else:
                bar = (
                    Content(" " * left)
                    + Content.styled(_bar(v / span, room, ink)[: max(1, room - left)], ink.of(k))
                    + Content.styled(f" {said(v)}", "$muted")
                )
            out.append((head if k == 0 else Content(" " * (name + 2))) + bar)
    return out + ([Content(""), *legend([n for n, _ in series], width, ink)] if len(series) > 1 else [])


def standing(
    labels: list[str],
    series: Series,
    width: int,
    height: int,
    ink: Ink,
    stacked: bool = False,
    about: tuple[str, str] = ("", ""),
) -> list[Content]:
    """Bars that stand. When there is no room for them, or some are below nought, they lie."""
    every = [v for _, values in series for v in values if v is not None]
    if not every:
        return []
    columns = [[(values[n] if n < len(values) else None) or 0 for _, values in series] for n in range(len(labels))]
    low, high, step = scale(0, max(map(sum, columns)) if stacked else max(every), 4)
    ticks = max(len(said(low + n * step)) for n in range(round((high - low) / step) + 1))
    slot = (width - ticks - 2) // max(1, len(labels))
    bars = 1 if stacked else len(series)
    if min(every) < 0 or slot < bars + 1 or max(map(cell_len, labels)) > slot * 2 + 8:
        return lying(labels, series, width, ink, stacked)
    wide = max(1, min(8 if bars == 1 else 5, (slot - 1) // bars))
    before = (slot - wide * bars) // 2
    rows = []
    for row in range(height - 1, -1, -1):
        line = Content("")
        for values in columns:
            line += Content(" " * before)
            stacks = [list(enumerate(values))] if stacked else [[(k, v)] for k, v in enumerate(values)]
            for stack in stacks:
                line += _piece(stack, row, height, high, wide, ink)
            line += Content(" " * (slot - before - wide * bars))
        rows.append(line)
    out = _framed(
        rows,
        low,
        high,
        step,
        [(label, n * slot + before + wide * bars // 2) for n, label in enumerate(labels)],
        width,
        about,
        ink,
    )
    return out + ([Content(""), *legend([n for n, _ in series], width, ink)] if len(series) > 1 else [])


def _piece(stack: list[tuple[int, float]], row: int, height: int, high: float, wide: int, ink: Ink) -> Content:
    """One line of one standing bar. Where two parts meet, the lower one is the letter and the upper one what is behind it."""
    at, parts = 0.0, []
    for k, v in stack:
        end = at + v / high * height
        inside = min(end, row + 1) - max(at, row)
        if v > 0 and inside > 0:
            parts.append((k, inside))
        at = end
    if not parts and row == 0 and at > 0:
        parts = [(stack[0][0], 0.125)]
    if not parts:
        return Content(" " * wide)
    k, share = parts[0]
    if not ink.fine:
        return Content.styled(
            ("#" if sum(p[1] for p in parts) >= 0.5 or row == 0 else " ") * wide,
            ink.of(max(parts, key=lambda p: p[1])[0]),
        )
    eighths = min(8, max(1, round(share * 8)))
    return Content.styled(
        "▁▂▃▄▅▆▇█"[eighths - 1] * wide,
        f"{ink.of(k)} on {ink.of(parts[1][0])}" if len(parts) > 1 and eighths < 8 else ink.of(k),
    )


# --- lines and points ----------------------------------------------------------


class _Paper:
    """Two dots across and four down in every letter. A letter has one colour, that of what was drawn last."""

    def __init__(self, wide: int, tall: int):
        self.wide, self.tall = wide, tall
        self.dots = [[0] * wide for _ in range(tall)]
        self.of = [[-1] * wide for _ in range(tall)]

    def dot(self, x: int, y: int, k: int) -> None:
        if 0 <= x < self.wide * 2 and 0 <= y < self.tall * 4:
            row, col = self.tall - 1 - y // 4, x // 2
            self.dots[row][col] |= ((0x40, 0x04, 0x02, 0x01), (0x80, 0x20, 0x10, 0x08))[x % 2][y % 4]
            self.of[row][col] = k

    def line(self, x: int, y: int, to_x: int, to_y: int, k: int) -> None:
        steps = max(abs(to_x - x), abs(to_y - y), 1)
        for n in range(steps + 1):
            self.dot(round(x + (to_x - x) * n / steps), round(y + (to_y - y) * n / steps), k)

    def rows(self, ink: Ink) -> list[Content]:
        return [
            Content.assemble(
                *(
                    ((chr(0x2800 + d) if ink.fine else "*") if d else " ", ink.of(k) if d else "")
                    for d, k in zip(dots, of)
                )
            )
            for dots, of in zip(self.dots, self.of)
        ]


def lines(
    labels: list[str],
    series: Series,
    width: int,
    height: int,
    ink: Ink,
    area: bool = False,
    steps: bool = False,
    about: tuple[str, str] = ("", ""),
) -> list[Content]:
    every = [v for _, values in series for v in values if v is not None]
    if not every:
        return []
    low, high, step = scale(min(every), max(every), 4)
    ticks = max(len(said(low + n * step)) for n in range(round((high - low) / step) + 1))
    wide = max(4, width - ticks - 2)
    paper, count = _Paper(wide, height), max(len(labels), *(len(v) for _, v in series))

    def where(n):
        return wide if count == 1 else round(n * (wide * 2 - 1) / (count - 1))

    def up(v):
        return round((v - low) / (high - low) * (height * 4 - 1))

    if area:  # All of them first, so that no line is hidden.
        for k, (_, values) in enumerate(series):
            for n, (a, b) in enumerate(zip(values, [*values[1:], None])):
                if a is None or b is None:
                    continue
                for x in range(where(n), where(n + 1) + 1):
                    top = up(a + (b - a) * ((x - where(n)) / max(1, where(n + 1) - where(n)) if not steps else 0))
                    for y in range(min(top, up(0)), max(top, up(0))):
                        if (x + y) % 2 == 0:
                            paper.dot(x, y, k)
    for k, (_, values) in enumerate(series):
        last = None
        for n, v in enumerate(values):
            if v is None:
                last = None
                continue
            x, y = where(n), up(v)
            if last is None:
                paper.dot(x, y, k)
            elif steps:
                paper.line(*last, x, last[1], k)
                paper.line(x, last[1], x, y, k)
            else:
                paper.line(*last, x, y, k)
            last = (x, y)
    out = _framed(
        paper.rows(ink), low, high, step, [(label, where(n) // 2) for n, label in enumerate(labels)], width, about, ink
    )
    return out + ([Content(""), *legend([n for n, _ in series], width, ink)] if len(series) > 1 else [])


def points(
    sets: list[tuple[str, list[tuple[float, float]]]],
    width: int,
    height: int,
    ink: Ink,
    about: tuple[str, str] = ("", ""),
) -> list[Content]:
    every = [p for _, ps in sets for p in ps]
    if not every:
        return []
    low, high, step = scale(min(y for _, y in every), max(y for _, y in every), 4, at_nought=False)
    left, end, by = scale(min(x for x, _ in every), max(x for x, _ in every), max(2, width // 14), at_nought=False)
    ticks = max(len(said(low + n * step)) for n in range(round((high - low) / step) + 1))
    wide = max(4, width - ticks - 2)

    def where(x):
        return round((x - left) / (end - left) * (wide - 1))

    grid = [[-1] * wide for _ in range(height)]
    for k, (_, ps) in enumerate(sets):
        for x, y in ps:
            grid[height - 1 - round((y - low) / (high - low) * (height - 1))][where(x)] = k
    rows = [
        Content.assemble(*((("●" if ink.fine else "o") if k >= 0 else " ", ink.of(k) if k >= 0 else "") for k in row))
        for row in grid
    ]
    out = _framed(
        rows,
        low,
        high,
        step,
        [(said(left + n * by), where(left + n * by)) for n in range(round((end - left) / by) + 1)],
        width,
        about,
        ink,
    )
    return out + ([Content(""), *legend([n for n, _ in sets], width, ink)] if len(sets) > 1 else [])


def shares(
    labels: list[str], values: list[float | None], width: int, ink: Ink, one_line: bool = False
) -> list[Content]:
    """Parts of a whole, with the share of each. In letters this says more than a circle."""
    found = [(label, v) for label, v in zip(labels, values) if v is not None]
    total = sum(max(0.0, v) for _, v in found)
    if not found:
        return []
    name = min(max(cell_len(label) for label, _ in found), max(6, width // 3))
    count = max(len(said(v)) for _, v in found)
    room = max(0, width - name - count - 11)
    out = [_line_of([max(0.0, v) for _, v in found], total, width, ink), Content("")] if one_line else []
    most = max(v for _, v in found) or 1
    for n, (label, v) in enumerate(found):
        share = f"{max(0.0, v) / total:.0%}" if total else ""
        bar = "" if one_line else _bar(max(0.0, v) / most, room, ink)
        out.append(
            Content.assemble(
                ("■ " if ink.fine else "# ", ink.of(n)),
                (cut(label, name), "$ink"),
                ("" if one_line else "  " + bar + " " * (room - len(bar)), ink.of(n)),
                (f"  {said(v):>{count}}", "$ink"),
                (f" {share:>4}", "$muted"),
            ).truncate(width)
        )
    return out


# --- tables --------------------------------------------------------------------


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]
    numeric: list[bool]

    def widths(self) -> list[int]:
        """As wide as each would like to be."""
        return [
            max(
                [
                    1,
                    cell_len(name),
                    *(cell_len(line) for row in self.rows for line in (row[n] if n < len(row) else "").split("\n")),
                ]
            )
            for n, name in enumerate(self.columns)
        ]

    def fit(self, width: int, first: int = 0) -> tuple[list[int], list[int]]:
        """Which columns stand there, and how wide. Long ones break before one is left out. The first always stays."""
        wants, least = self.widths(), 10
        shown = [0, *range(max(1, first), len(self.columns))] if self.columns else []
        while (
            len(shown) > 1
            and sum(min(wants[n], wants[n] if self.numeric[n] else least) for n in shown) + 2 * (len(shown) - 1) > width
        ):
            shown.pop()
        wide = [wants[n] for n in shown]
        over = sum(wide) + 2 * (len(wide) - 1) - width
        while over > 0:
            n = max(range(len(wide)), key=lambda i: wide[i] - (1000 if self.numeric[shown[i]] and len(wide) > 1 else 0))
            if wide[n] <= 1:
                break
            wide[n] -= 1
            over -= 1
        return shown, wide


def table(
    t: Table, width: int, ink: Ink, first: int = 0, most: int = 0, mark: Callable[[int, int], str] | None = None
) -> list[Content]:
    """`mark` gives a style for a cell, by row and column."""
    if not t.columns:
        return []
    shown, wide = t.fit(width, first)
    rows = t.rows[:most] if most else t.rows
    broken = [[wrap(row[n] if n < len(row) else "", w) for n, w in zip(shown, wide)] for row in rows]
    airy = any(len(cell) > 1 for row in broken for cell in row)
    rule = Content.styled(("─" if ink.fine else "-") * min(width, sum(wide) + 2 * (len(wide) - 1)), "$line")

    def laid(cells: list[list[str]], style: Callable[[int], str]) -> list[Content]:
        out = []
        for line in range(max(map(len, cells))):
            pieces: list[Any] = []
            for i, (n, w, cell) in enumerate(zip(shown, wide, cells)):
                text = cell[line] if line < len(cell) else ""
                gap = " " * (w - cell_len(text))
                pieces += [("  " if i else "", ""), (gap + text if t.numeric[n] else text + gap, style(n))]
            out.append(Content.assemble(*pieces))
        return out

    out = laid([wrap(t.columns[n], w) for n, w in zip(shown, wide)], lambda _: "$muted bold") + [rule]
    for r, row in enumerate(broken):
        if airy and r:
            out.append(Content(""))
        out += laid(row, lambda n, r=r: (mark(r, n) if mark else "") or "$ink")
    return out
