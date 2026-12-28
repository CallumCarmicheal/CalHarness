"""Pictures as text that a terminal draws: Sixel, one piece for each line of the screen, so that lines can be drawn, moved and covered one by one like any others."""

from __future__ import annotations

import re

from PIL import Image

_RUN = re.compile(rb"(.)\1{3,}", re.S)
_PLUS = bytes(min(i + 63, 255) for i in range(256))  # Six dots, one above the other, are one letter from "?" on.
_BITS = [[bytes(1 << k if i == c else 0 for i in range(256)) for k in range(6)] for c in range(256)]
FEW = 48  # Colours of a line while something moves.


def _band(rows: list[bytes], used: set[int]) -> str:
    """Six rows of dots, one colour after the other. Only the part between the first and the last dot of a colour is looked at."""
    out = []
    here = set().union(*rows)
    used |= here
    for c in here:
        mine = [(k, row, at) for k, row in enumerate(rows) if (at := row.find(c)) >= 0]
        first, end = min(at for _, _, at in mine), max(row.rfind(c) for _, row, _ in mine) + 1
        six = 0
        for k, row, _ in mine:
            six |= int.from_bytes(row[first:end].translate(_BITS[c][k]), "big")
        said = _RUN.sub(
            lambda m: b"!%d%c" % (len(m[0]), m[1][0]), six.to_bytes(end - first, "big").translate(_PLUS)
        ).decode("ascii")
        out.append(f"#{c}{'?' * first if first < 4 else f'!{first}?'}{said}")
    return "$".join(out)


def line(picture: Image.Image, quick: bool = False, colours: int = 255) -> str:
    """One line of the screen, with colours of its own, so that even large pictures with many shades look smooth. `quick`: with few of them, for what moves."""
    wide, high = picture.size
    few = (
        picture.quantize(FEW, Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        if quick
        else picture.quantize(colours, dither=Image.Dither.NONE)
    )
    palette, dots = few.getpalette() or [], few.tobytes()
    used: set[int] = set()
    bands = [
        _band([dots[n * wide : (n + 1) * wide] for n in range(y, min(y + 6, high))], used) for y in range(0, high, 6)
    ]
    names = "".join(
        f"#{c};2;{round(palette[c * 3] / 2.55)};{round(palette[c * 3 + 1] / 2.55)};{round(palette[c * 3 + 2] / 2.55)}"
        for c in sorted(used)
    )
    return f'\x1bP0;1;0q"1;1;{wide};{high}{names}{"-".join(bands)}\x1b\\'


def lines(picture: Image.Image, high: int, colours: int = 255) -> list[str]:
    """`high` is how many dots a line of the screen has. The picture has to be a whole number of lines high."""
    wide, tall = picture.size
    picture = picture.convert("RGB")
    return [line(picture.crop((0, top, wide, min(top + high, tall))), colours=colours) for top in range(0, tall, high)]
