"""Cuts the small previews of the README out of the large pictures in docs/media. Run it after those have changed, and look at the result."""

from pathlib import Path

from PIL import Image

MEDIA = Path(__file__).resolve().parents[2] / "docs" / "media"
# The part that matters, without the sidebar: left, top, right, bottom. All have the same shape.
PARTS = {
    "forge-sets": (421, 843, 1241, 1474),
    "terminal-forge": (405, 100, 1600, 1019),
    "monitor": (279, 0, 1839, 1200),
}

for name, part in PARTS.items():
    picture = Image.open(MEDIA / f"{name}.png").convert("RGB").crop(part)
    picture.resize((640, 492), Image.Resampling.LANCZOS).save(MEDIA / f"small-{name}.jpg", quality=88, optimize=True)
