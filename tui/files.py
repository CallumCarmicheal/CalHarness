"""Files of this computer for a message: finding them, reading them as the server takes them, and what is in the clipboard. The same limits as upload.ts."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

MOST = 40_000_000  # Bytes of one file.
PICTURE = 6_000_000
KEPT = 25 * 1024 * 1024
SIDE = 2048
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif", ".ico"}
SKIPPED = {"node_modules", "__pycache__", "venv", "target", "dist", "build"}
LISTED = 20_000
TYPED = re.compile(r"(?:^|[\s(\[“'])@(\"[^\"]*|[^\s\"]*)$")  # What is written after an @, up to the cursor.
NAMED = re.compile(r"(?:(?<=^)|(?<=[\s(\[“']))@(?:\"([^\"\n]+)\"|([^\s\"]+))", re.M)


class Unusable(Exception):
    """A file that cannot go along, in words for the user."""


def _has_prompt(data: bytes) -> bool:
    """Whether an image generator may have written its prompt into a picture, which drawing it again would lose."""
    ends = (data[:500_000] + data[-500_000:]).replace(b"\0", b"")
    return bool(re.search(rb'Steps: ?\d|"class_type"|NovelAI|"sui_image_params"|invokeai', ends, re.I))


def _smaller(name: str, data: bytes) -> bytes:
    """Photos are far larger than a model looks at, and it cannot read every type, so those are drawn anew."""
    from PIL import Image, ImageOps  # Slow to load, and most messages have no picture.

    try:
        with Image.open(io.BytesIO(data)) as picture:
            kind = picture.format
            usual = kind in ("PNG", "JPEG", "WEBP")
            if usual and (
                max(picture.size) <= SIDE
                and len(data) < PICTURE
                or len(data) <= KEPT
                and (kind == "PNG" or _has_prompt(data))
            ):
                return data
            drawn = ImageOps.exif_transpose(picture)
            drawn.thumbnail((SIDE, SIDE))
            out = io.BytesIO()
            if kind == "JPEG":
                drawn.convert("RGB").save(out, "JPEG", quality=92)
            else:
                drawn.convert("RGBA").save(out, "PNG")
            return out.getvalue()
    except Exception as error:  # noqa: BLE001 - Whatever a broken picture does to the reader.
        raise Unusable(f"{name} could not be read as a picture: {error}") from None


def body_of(file: Path) -> dict[str, str]:
    """Blocking. What POST /attachments wants."""
    try:
        if file.is_dir():
            raise Unusable(f"{file} is a folder. Only files can go along.")
        if not file.is_file():
            raise Unusable(f"There is no file {file}.")
        if file.stat().st_size > MOST:
            raise Unusable(f"{file.name} is too large.")
        data = file.read_bytes()
    except OSError as error:
        raise Unusable(f"{file} could not be read: {error.strerror or error}") from None
    if file.suffix.lower() in PICTURES:
        data = _smaller(file.name, data)
    return {"name": file.name, "data": base64.b64encode(data).decode()}


def text_body(name: str, text: str) -> dict[str, str]:
    return {"name": name, "data": base64.b64encode(text.encode()).decode()}


def named_as(name: str, data: bytes) -> str:
    """The name with the ending of a JPG if it is one."""
    return name[:-4] + ".jpg" if name.lower().endswith(".png") and data[:3] == b"\xff\xd8\xff" else name


def safe_name(name: str) -> str:
    """A name that every system takes as one file, wherever it came from."""
    name = re.sub(r'[<>:"/\\\\|?*\x00-\x1f]', "-", name).strip(" .")[:150] or "file"
    return f"_{name}" if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name) else name


def full(path: str) -> Path:
    return Path(os.path.abspath(os.path.expanduser(path)))


def mention(path: str) -> str:
    return f'@"{path}"' if re.search(r"\s", path) else f"@{path}"


def dropped(text: str) -> list[Path]:
    """The files a terminal wrote because they were dropped on it: each with its whole path, in quotes or with backslashes before spaces. Empty for any other text."""
    text = text.strip()
    if not text or len(text) > 8000 or "\n" in text and len(text.split("\n")) > 50:
        return []
    whole = [text.strip("\"'")]
    if sys.platform == "win32":
        parts = [a or b for a, b in re.findall(r'"([^"]+)"|(\S+)', text)]
    else:
        parts = [
            a or b or re.sub(r"\\(.)", r"\1", c)
            for a, b, c in re.findall(r"'([^']+)'|\"([^\"]+)\"|((?:\\.|\S)+)", text)
        ]
    for given in (whole, parts):
        files = []
        for path in given:
            if path.startswith("file://"):
                path = unquote(urlsplit(path).path)
                path = path[1:] if sys.platform == "win32" else path
            # Never ask another computer because of a text that was pasted.
            if path.startswith(("\\\\", "//")) or not os.path.isabs(path):
                break
            with contextlib.suppress(OSError, ValueError):
                if os.path.isfile(path):
                    files.append(Path(path))
                    continue
            break
        else:
            return files
    return []


class Finder:
    """The files below the folder the app was started in, and those of any other folder that is written out."""

    def __init__(self, root: Path | None = None):
        self.root = root or Path.cwd()
        self.kept: dict[str, tuple[float, list[str]]] = {}
        self.loading: set[str] = set()

    def place(self, word: str) -> str:
        """The folder that a beginning such as `../src/ma` lies in, or nothing for the files from here on down."""
        word = word.replace("\\", "/") if sys.platform == "win32" else word
        if word.startswith(("/", "~", "./", "../")) or re.match(r"[A-Za-z]:/", word) and sys.platform == "win32":
            return word.rpartition("/")[0] + "/" if "/" in word else ""
        return ""

    def known(self, word: str) -> bool:
        found = self.kept.get(self.place(word))
        return bool(found) and time.monotonic() - found[0] < 10

    async def load(self, word: str) -> bool:
        """False when it is being looked up already. Who asked first shows what comes."""
        place = self.place(word)
        if place in self.loading:
            return False
        self.loading.add(place)
        try:
            files = await asyncio.to_thread(self._folder if place else self._below, place)
            self.kept[place] = (time.monotonic(), files)
            return True
        finally:
            self.loading.discard(place)

    def _folder(self, place: str) -> list[str]:
        if place.startswith("//"):
            return []
        try:
            with os.scandir(self.root / os.path.expanduser(place)) as found:
                return sorted(place + e.name + ("/" if e.is_dir() else "") for _, e in zip(range(LISTED), found))
        except OSError:
            return []

    def _below(self, _: str) -> list[str]:
        """What Git knows of, so that nothing it ignores is offered. Without it: everything but what is hidden."""
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            said = subprocess.run(
                ["git", "-c", "core.fsmonitor=false", "ls-files", "-co", "--exclude-standard", "-z"],
                cwd=self.root,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            if said.returncode == 0 and said.stdout:
                return self._with_folders(said.stdout.decode("utf-8", "replace").split("\0")[:LISTED])
        files, end = [], time.monotonic() + 2
        for folder, folders, names in os.walk(self.root):
            folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in SKIPPED)
            inside = os.path.relpath(folder, self.root).replace("\\", "/")
            files += [n if inside == "." else f"{inside}/{n}" for n in sorted(names) if not n.startswith(".")]
            if len(files) > LISTED or time.monotonic() > end:
                break
        return self._with_folders(files[:LISTED])

    @staticmethod
    def _with_folders(files: list[str]) -> list[str]:
        folders = {f[: i + 1] for f in files for i, c in enumerate(f) if c == "/"}
        return [*sorted(f for f in files if f), *sorted(folders)]

    def find(self, word: str, most: int = 12) -> list[str]:
        """Best first: the name begins with it, the name has it, the path has it, its letters in this order."""
        files, wanted = (
            self.kept.get(self.place(word), (0, []))[1],
            (word.replace("\\", "/") if sys.platform == "win32" else word).lower(),
        )
        loose = (
            re.compile(".*?".join(map(re.escape, wanted))) if 1 < len(wanted) < 40 and not self.place(word) else None
        )
        rated = []
        for path in files:
            low = path.lower()
            name = low.rstrip("/").rpartition("/")[2]
            if low.startswith(wanted):
                rank = 0
            elif name.startswith(wanted):
                rank = 1
            elif wanted in name:
                rank = 2
            elif wanted in low:
                rank = 3
            elif loose and loose.search(low):
                rank = 4
            else:
                continue
            rated.append((rank, low.rstrip("/").count("/"), len(path), path))
        return [path for *_, path in sorted(rated)[:most]]


def clipboard_text() -> str | None:
    """Blocking. None when this computer does not tell."""
    if sys.platform == "win32":
        return _windows_clipboard()
    command = (
        ["pbpaste"]
        if sys.platform == "darwin"
        else ["wl-paste", "--no-newline"]
        if os.environ.get("WAYLAND_DISPLAY")
        else ["xclip", "-selection", "clipboard", "-o"]
        if os.environ.get("DISPLAY")
        else []
    )
    if not command or not shutil.which(command[0]):
        return None
    try:
        done = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return None if done.returncode else done.stdout.decode("utf-8", "replace")


def _windows_clipboard() -> str | None:
    """Asked directly: a PowerShell takes half a second to start."""
    import ctypes

    text_kind = 13  # CF_UNICODETEXT
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.OpenClipboard.argtypes = [ctypes.c_void_p]
    user.GetClipboardData.restype = kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = [ctypes.c_void_p]
    if not user.OpenClipboard(None):
        return None
    try:
        held = user.GetClipboardData(text_kind)
        at = kernel.GlobalLock(held) if held else None
        if not at:
            return None
        try:
            return ctypes.wstring_at(at)
        finally:
            kernel.GlobalUnlock(held)
    finally:
        user.CloseClipboard()


def from_clipboard() -> tuple[list[Path], Path | None]:
    """Blocking. Files that were copied, or a picture, which is written into a file that the caller takes away again."""
    handle, name = tempfile.mkstemp(".png", "calharness-")
    os.close(handle)
    file, made = Path(name), False

    def run(*command: str, out: bool = False) -> str:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            if out:
                with file.open("wb") as to:
                    subprocess.run(
                        command, stdout=to, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=15, check=False
                    )
                return ""
            return subprocess.run(
                command, capture_output=True, stdin=subprocess.DEVNULL, timeout=15, check=False
            ).stdout.decode("utf-8", "replace")
        return ""

    try:
        if sys.platform == "win32":
            script = (
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $c=[Windows.Forms.Clipboard]; "
                "if($c::ContainsFileDropList()){$c::GetFileDropList()} elseif($i=$c::GetImage()){$i.Save($env:CALHARNESS_PICTURE,[Drawing.Imaging.ImageFormat]::Png)}"
            )
            environment = {**os.environ, "CALHARNESS_PICTURE": name}
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                said = subprocess.run(
                    ["powershell", "-NoProfile", "-STA", "-Command", script],
                    env=environment,
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    timeout=20,
                    check=False,
                ).stdout
                if files := [Path(line) for line in said.decode("utf-8", "replace").splitlines() if line.strip()]:
                    return files, None
        elif sys.platform == "darwin":
            run(
                "osascript",
                "-e",
                "on run a",
                "-e",
                "set f to open for access (POSIX file (item 1 of a)) with write permission",
                "-e",
                "write (the clipboard as «class PNGf») to f",
                "-e",
                "close access f",
                "-e",
                "end run",
                name,
            )
        elif os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-paste"):
            run("wl-paste", "--type", "image/png", out=True)
        elif os.environ.get("DISPLAY") and shutil.which("xclip"):
            run("xclip", "-selection", "clipboard", "-t", "image/png", "-o", out=True)
        made = file.stat().st_size > 0
        return [], file if made else None
    finally:
        if not made:
            file.unlink(missing_ok=True)
