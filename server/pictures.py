"""Scales images down before a model looks at them."""

from __future__ import annotations

import base64
import io
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps

MODEL_TYPES = {"JPEG", "PNG", "WEBP"}  # What LM Studio reads.


class Unreadable(Exception):
    pass


def scaled(source: Path | bytes, side: int) -> tuple[bytes, str]:
    """The image with no edge longer than side, and its media type. Of a moving image, the first frame."""
    try:
        data = source.read_bytes() if isinstance(source, Path) else source
        with Image.open(io.BytesIO(data)) as image:
            if image.format in MODEL_TYPES and max(image.size) <= side and image.getexif().get(0x0112, 1) == 1:
                return data, f"image/{image.format.lower()}"
            image.draft("RGB", (side, side))  # Lets a large JPEG be read small straight away.
            picture = ImageOps.exif_transpose(image)
            clear = picture.has_transparency_data
            picture = picture.convert("RGBA" if clear else "RGB")
            picture.thumbnail((side, side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            if clear:
                picture.save(out, "PNG")
            else:
                picture.save(out, "JPEG", quality=88)
            return out.getvalue(), "image/png" if clear else "image/jpeg"
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise Unreadable("This image could not be read.") from error


@lru_cache(maxsize=32)
def data_url(path: Path, side: int) -> str | None:
    """For a request. Files in the media folder never change, so the answer can be kept."""
    try:
        data, kind = scaled(path, side)
    except Unreadable:
        return None
    return f"data:{kind};base64,{base64.b64encode(data).decode()}"
