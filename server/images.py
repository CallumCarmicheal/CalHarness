"""Shows images from the user's own disk, only from folders the user allowed."""

from __future__ import annotations

import os
import sys
from pathlib import Path

TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".webp": "image/webp", ".avif": "image/avif", ".bmp": "image/bmp",
}


class Refused(Exception):
    pass


def pictures_folder() -> str:
    """The real Pictures folder: Windows users often have it moved, for example into OneDrive."""
    if sys.platform == "win32":
        import winreg

        try:
            key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                return os.path.normpath(os.path.expandvars(winreg.QueryValueEx(handle, "My Pictures")[0]))
        except OSError:
            pass
    return str(Path.home() / "Pictures")


def contains(folder: str, path: str) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(folder)]) == os.path.normcase(folder)
    except ValueError:  # Different drives.
        return False


def find_image(path: str, folders: list[str]) -> tuple[Path, str]:
    """The file and its type, or Refused. Blocking: call it off the event loop."""
    path = os.path.normpath(path)
    allowed = [os.path.normpath(f) for f in folders]
    # Compare as text first. Only opening a network path can already send credentials to another machine.
    if "\0" in path or not os.path.isabs(path) or not any(contains(f, path) for f in allowed):
        raise Refused(f"{path} is not in a folder CalHarness may show images from. Add its folder in Settings.")
    kind = TYPES.get(os.path.splitext(path)[1].lower())
    if not kind:
        raise Refused(f"{path} is not an image type browsers can show.")
    try:
        real = Path(path).resolve(strict=True)
        # A link inside the folder may lead out of it.
        if not any(contains(os.path.realpath(f), str(real)) for f in allowed):
            raise Refused(f"{path} leads to a file outside the allowed folders.")
    except (OSError, ValueError):
        raise Refused(f"There is no file at {path}.")
    if not real.is_file() or real.suffix.lower() not in TYPES:
        raise Refused(f"There is no image at {path}.")
    return real, kind
