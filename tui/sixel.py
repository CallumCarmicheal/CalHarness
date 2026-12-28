"""Pictures as text that a terminal draws: Sixel, one piece for each line of the screen, so that lines can be drawn, moved and covered one by one like any others."""

from __future__ import annotations

import re

from PIL import Image

_RUN = re.compile(rb"(.)\1{3,}", re.S)
_PLUS = bytes(min(i + 63, 255) for i in range(256))  # Six dots, one above the other, are one letter from "?" on.
_BITS = [[bytes(1 << k if i == c else 0 for i in range(256)) for k in range(6)] for c in range(256)]


def lines(picture: Image.Image, high: int, colours: int = 255) -> list[str]:
    """`high` is how many dots a line of the screen has. The picture has to be a whole number of lines high."""
    wide, tall = picture.size
    picture = picture.convert("RGB")
    out = []
    for top in range(0, tall, high):
        # Each line has colours of its own, so that even large pictures with many shades look smooth.
        few = picture.crop((0, top, wide, min(top + high, tall))).quantize(colours, dither=Image.Dither.NONE)
        palette, dots = few.getpalette() or [], few.tobytes()
        names = [f"#{c};2;{round(r / 2.55)};{round(g / 2.55)};{round(b / 2.55)}" for c, (r, g, b) in enumerate(zip(*[iter(palette)] * 3))]
        used: set[int] = set()
        bands = []
        for y in range(0, few.height, 6):
            rows = [dots[n * wide:(n + 1) * wide] for n in range(y, min(y + 6, few.height))]
            here = set().union(*rows)
            used |= here
            band = []
            for c in here:
                six = 0
                for k, row in enumerate(rows):
                    if c in row:
                        six |= int.from_bytes(row.translate(_BITS[c][k]), "big")
                said = six.to_bytes(wide, "big").translate(_PLUS).rstrip(b"?")
                band.append(f"#{c}" + _RUN.sub(lambda m: b"!%d%c" % (len(m[0]), m[1][0]), said).decode("ascii"))
            bands.append("$".join(band))
        out.append(f'\x1bP0;1;0q"1;1;{wide};{min(high, tall - top)}' + "".join(names[c] for c in sorted(used)) + "-".join(bands) + "\x1b\\")
    return out
