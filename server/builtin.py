"""Tools that are part of the app."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from . import media, pictures
from .images import TYPES, Refused, contains, find_image
from .prompt import TOOL_SIDE
from .tools import Tool, ToolError, ToolResult

PAGE = 50
VIEW_LIMIT = 5


class LocalImages:
    """Lets the model find and look at images in the folders the user allowed."""

    id = "images"
    title = "Images on this computer"

    def __init__(self, folders: Callable[[], Awaitable[list[str]]], media_dir: Path):
        self._folders, self._media_dir = folders, media_dir

    def tools(self) -> list[Tool]:
        return [Tool(self.id, "list_images", (
            "List image files on the user's computer, newest first. Only folders the user allowed can be listed; by "
            "default that is their Pictures folder. Each path can be used as an image address in an openui-lang block."
        ), {"type": "object", "properties": {
            "folder": {"type": "string", "description": "Full path, or a path below an allowed folder. Leave out to start at the top."},
            "include_subfolders": {"type": "boolean", "description": "Also look in the folders below. Default false."},
            "limit": {"type": "integer", "description": f"How many to list, at most 200. Default {PAGE}."},
            "offset": {"type": "integer", "description": "How many to skip, for the next page. Default 0."},
        }}), Tool(self.id, "view_images", (
            f"Look at up to {VIEW_LIMIT} images, to describe, compare or choose them. A file name does not tell what an image shows. "
            "Takes paths from list_images and addresses that start with /api/media/."
        ), {"type": "object", "required": ["paths"], "properties": {
            "paths": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": VIEW_LIMIT},
        }}, needs_vision=True)]

    def notes(self) -> str:
        return ""

    async def call(self, tool: str, args: dict[str, Any]) -> ToolResult:
        folders = await self._folders()
        if tool == "view_images":
            return await asyncio.to_thread(view_images, folders, self._media_dir, args)
        return ToolResult(await asyncio.to_thread(list_images, folders, args))


def _number(args: dict[str, Any], key: str, default: int, top: int) -> int:
    try:
        return max(0, min(top, int(args.get(key, default))))
    except (TypeError, ValueError):
        raise ToolError(f"{key} must be a whole number.") from None


def list_images(allowed: list[str], args: dict[str, Any]) -> str:
    allowed = [os.path.normpath(f) for f in allowed]
    wanted = str(args.get("folder") or "").strip()
    if not allowed:
        raise ToolError("The user has not allowed any image folders. They can add one in Settings.")
    if not wanted and len(allowed) > 1:
        return json.dumps({"allowed_folders": [Path(f).as_posix() for f in allowed]}, ensure_ascii=False)
    if not wanted:
        folder = allowed[0]
    elif os.path.isabs(wanted):
        folder = os.path.normpath(wanted)
    else:
        options = [os.path.normpath(os.path.join(f, wanted)) for f in allowed]
        folder = next((o for o, f in zip(options, allowed) if contains(f, o) and os.path.isdir(o)), options[0])
    # As text first, then for real: see find_image.
    if not any(contains(f, folder) for f in allowed) or not any(contains(os.path.realpath(f), os.path.realpath(folder)) for f in allowed):
        raise ToolError(f"That folder is not allowed. Allowed: {', '.join(Path(f).as_posix() for f in allowed)}")
    if not os.path.isdir(folder):
        raise ToolError(f"There is no folder at {Path(folder).as_posix()}.")

    found: list[tuple[float, str]] = []
    subfolders: list[str] = []

    def scan(path: str, deep: bool) -> None:
        try:
            entries = list(os.scandir(path))
        except OSError:
            return
        for entry in entries:
            try:
                if entry.is_symlink() or getattr(entry, "is_junction", bool)():
                    continue
                if entry.is_dir():
                    if path == folder:
                        subfolders.append(entry.name)
                    if deep:
                        scan(entry.path, True)
                elif os.path.splitext(entry.name)[1].lower() in TYPES:
                    found.append((entry.stat().st_mtime, entry.path))
            except OSError:
                continue

    scan(folder, bool(args.get("include_subfolders")))
    found.sort(key=lambda item: (-item[0], item[1]))
    offset, limit = _number(args, "offset", 0, 10**9), _number(args, "limit", PAGE, 200)
    return json.dumps({
        "folder": Path(folder).as_posix(),
        "total": len(found),
        "images": [Path(p).as_posix() for _, p in found[offset:offset + limit]],
        "subfolders": sorted(subfolders),
    }, ensure_ascii=False)


def view_images(allowed: list[str], media_dir: Path, args: dict[str, Any]) -> ToolResult:
    paths = args.get("paths")
    paths = [paths] if isinstance(paths, str) else paths
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
        raise ToolError("paths must be a list of image paths.")
    lines, images = [], []
    for path in paths[:VIEW_LIMIT]:
        try:
            found = media.find(media_dir, path.removeprefix("/api/media/")) if path.startswith("/api/media/") else find_image(path, allowed)
            if not found:
                raise Refused(f"There is no image at {path}.")
            images.append(pictures.scaled(found[0], TOOL_SIDE))
            lines.append(f"Image {len(images)}: {path}")
        except (Refused, pictures.Unreadable) as error:
            lines.append(f"Not shown: {path}. {error}")
    if len(paths) > VIEW_LIMIT:
        lines.append(f"Only the first {VIEW_LIMIT} were opened. Call again for the others.")
    return ToolResult("\n".join(lines), images, error=not images, captioned=True)
