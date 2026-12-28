"""data/mcp.json, in the common {"mcpServers": {...}} format, and keeping its secrets out of the browser."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MASK = "••••••"
NAME = re.compile(r"[\w][\w .-]{0,63}")
SECRET_WORD = r"[\w-]*(?:key|token|secret|password|passwd|auth|credential)[\w-]*"
SECRET_FLAG = re.compile(rf"--?{SECRET_WORD}", re.I)
SECRET_VALUE = re.compile(rf"((?:^|[?&;\s]|--?){SECRET_WORD}=)([^&;\s]+)|(://[^/@\s:]*:)([^/@\s]+)(?=@)", re.I)
BEARER = re.compile(r"(\bBearer\s+)(\S+)", re.I)
RESERVED = {"images"}

Servers = dict[str, dict[str, Any]]


class ConfigError(Exception):
    pass


def lm_studio_file() -> Path | None:
    home = Path.home()
    return next(
        (p for p in (home / ".lmstudio" / "mcp.json", home / ".cache" / "lm-studio" / "mcp.json") if p.is_file()), None
    )


def parse(text: str) -> Servers:
    """Accepts a whole config or just the part inside mcpServers."""
    try:
        data = json.loads(text or "{}")
    except ValueError as error:
        raise ConfigError(f"This is not valid JSON: {error}") from None
    if isinstance(data, dict) and "mcpServers" in data:
        data = data["mcpServers"]
    if not isinstance(data, dict):
        raise ConfigError('Expected {"mcpServers": {"name": {...}}}')
    return data


def check(name: str, config: Any) -> None:
    if not NAME.fullmatch(name) or name in RESERVED:
        raise ConfigError(f"{name!r} cannot be used as a server name. Use letters, numbers, spaces, dots and dashes.")
    if not isinstance(config, dict):
        raise ConfigError(f"{name}: expected an object with a command or a url")
    command, url = config.get("command"), config.get("url")
    if bool(command) == bool(url):
        raise ConfigError(f"{name}: give either a command or a url")
    if url and (not isinstance(url, str) or urlsplit(url).scheme not in ("http", "https")):
        raise ConfigError(f"{name}: the url must start with http:// or https://")
    if command and not isinstance(command, str):
        raise ConfigError(f"{name}: command must be text")
    if not isinstance(config.get("args", []), list) or not all(
        isinstance(a, (str, int, float)) for a in config.get("args", [])
    ):
        raise ConfigError(f"{name}: args must be a list of text")
    for key in ("env", "headers"):
        values = config.get(key, {})
        if not isinstance(values, dict) or not all(isinstance(v, (str, int, float)) for v in values.values()):
            raise ConfigError(f"{name}: {key} must map names to text")


def read(path: Path) -> Servers:
    return parse(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def write(path: Path, servers: Servers) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps({"mcpServers": servers}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(fresh, path)


# --- secrets --------------------------------------------------------------


def _split(text: str) -> tuple[str, list[str]]:
    """The text with its secrets masked, and those secrets."""
    found: list[str] = []

    def hide(match: re.Match) -> str:
        at = 1 if match[1] is not None else 3
        found.append(match[at + 1])
        return match[at] + MASK

    def hide_bearer(match: re.Match) -> str:
        if match[2] == MASK:
            return match[0]
        found.append(match[2])
        return match[1] + MASK

    return BEARER.sub(hide_bearer, SECRET_VALUE.sub(hide, text)), found


def _masked_args(args: list[Any]) -> list[tuple[str, list[str]]]:
    out = []
    for i, arg in enumerate(map(str, args)):
        after_flag = i > 0 and SECRET_FLAG.fullmatch(str(args[i - 1])) and not arg.startswith("-")
        out.append((MASK, [arg]) if after_flag else _split(arg))
    return out


def mask(config: dict[str, Any]) -> dict[str, Any]:
    """Every env and header value is hidden: there is no telling which of them matter."""
    out = dict(config)
    for key in ("env", "headers"):
        if key in config:
            out[key] = dict.fromkeys(config[key], MASK)
    if "args" in config:
        out["args"] = [text for text, _ in _masked_args(config["args"])]
    if "url" in config:
        out["url"] = _split(config["url"])[0]
    return out


def unmask(new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    """Puts back the secrets the user left masked."""
    out = dict(new)
    for key in ("env", "headers"):
        if isinstance(new.get(key), dict):
            before = old.get(key, {})
            out[key] = {k: before.get(k, v) if v == MASK else v for k, v in new[key].items()}
    if isinstance(new.get("args"), list) and "args" in old:
        waiting = [
            (text, original) for (text, secrets), original in zip(_masked_args(old["args"]), old["args"]) if secrets
        ]
        out["args"] = []
        for arg in new["args"]:
            at = next((i for i, (text, _) in enumerate(waiting) if text == arg), None)
            out["args"].append(arg if at is None else waiting.pop(at)[1])
    if "url" in old and new.get("url") == mask(old)["url"]:
        out["url"] = old["url"]
    if MASK in json.dumps(out, ensure_ascii=False):
        raise ConfigError(f"A hidden value ({MASK}) could not be matched to the saved one. Type it in again.")
    return out


def secrets(config: dict[str, Any]) -> list[str]:
    found = [str(v) for key in ("env", "headers") for v in config.get(key, {}).values()]
    found += [s.split(" ", 1)[1] for s in found if s.lower().startswith("bearer ")]
    found += [s for _, hidden in _masked_args(config.get("args", [])) for s in hidden]
    found += _split(config.get("url", ""))[1]
    # Short values such as "1" or "true" are not secrets, and hiding them would garble the text.
    return sorted({s for s in found if len(s) >= 6}, key=len, reverse=True)


def scrub(text: str, *configs: dict[str, Any]) -> str:
    for config in configs:
        for secret in secrets(config):
            text = text.replace(secret, MASK)
    return text
