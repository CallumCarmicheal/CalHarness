"""Where search results come from. None of these needs an account or a key.

To add one: a function that gets the words and gives `Hit`s, and its line in `ENGINES`. One that does not want to answer raises `Refused`, and the next
takes over. When one asks whether a person is searching, that is respected: it is left alone for a while, never got around.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2

from .web_page import _all, _inline, _plain, _Tree
from .web_reach import HEADERS

SECONDS, MOST = 20, 8
# One that offers programs a way in is told that a program asks, but not which one or whose. Exa refuses one that looks like a browser.
PROGRAM = {"User-Agent": "LocalChatApp/1.0 (desktop app, one search per question of its user)"}
REST = 10 * 60  # Seconds an engine that refused is left alone.
ABOUT, TITLE = 400, 200  # Characters of what a result says.


class Refused(Exception):
    """The text says why, and follows the name of the engine."""


@dataclass
class Hit:
    title: str
    url: str
    about: str = ""
    date: str = ""


def _client(headers: dict[str, str] = PROGRAM) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=SECONDS, headers=headers)


def _json(answer: httpx2.Response) -> Any:
    if answer.status_code != 200:
        raise Refused(f"answered with the error {answer.status_code}")
    try:
        return answer.json()
    except ValueError as error:
        raise Refused("gave an answer that is not JSON") from error


async def searxng(words: str, address: str) -> list[Hit]:
    """The user's own, so it may be on this computer or in the network."""
    async with _client() as client:
        answer = await client.get(f"{address.rstrip('/')}/search", params={"q": words, "format": "json"})
    if answer.status_code == 403:
        raise Refused("does not give JSON. Its settings.yml needs json below search, formats")
    found = _json(answer)
    return [
        Hit(str(r.get("title") or ""), str(r.get("url") or ""), str(r.get("content") or ""), str(r.get("publishedDate") or "")[:10])
        for r in (found.get("results") or [] if isinstance(found, dict) else [])
        if isinstance(r, dict)
    ]  # fmt: skip


def duckduckgo_page(source: str) -> list[Hit]:
    tree = _Tree()
    tree.feed(source)
    out: list[Hit] = []
    for a in _all(tree.root, {"a"}):
        kinds, text = a.attrs.get("class", "").split(), _inline(_plain(a)).strip()
        if "result__a" in kinds:
            url = a.attrs.get("href", "")
            if "uddg=" in url:
                url = parse_qs(urlsplit(url).query).get("uddg", [""])[0]
            out.append(Hit(text, url))
        elif "result__snippet" in kinds and out:
            out[-1].about = text
    return [h for h in out if not (urlsplit(h.url).hostname or "").endswith("duckduckgo.com")]  # Those are adverts.


async def duckduckgo(words: str, address: str) -> list[Hit]:
    async with _client(HEADERS) as client:
        answer = await client.post("https://html.duckduckgo.com/html/", data={"q": words})
    if answer.status_code == 202 or re.search(r"anomaly-modal|challenge-form", answer.text):
        raise Refused("wants to know whether a person is searching")
    if answer.status_code != 200:
        raise Refused(f"answered with the error {answer.status_code}")
    return duckduckgo_page(answer.text)


def exa_text(text: str) -> list[Hit]:
    out = []
    for part in re.split(r"\n---\n", text):
        said = {k: v.strip() for k, v in re.findall(r"^(Title|URL|Published): (.*)$", part, re.M)}
        about = part.split("Highlights:\n", 1)[-1] if "Highlights:\n" in part else ""
        if said.get("URL"):
            date = said.get("Published", "")[:10]
            out.append(Hit(said.get("Title", ""), said["URL"], about, date if date[:1].isdigit() else ""))
    return out


async def exa(words: str, address: str) -> list[Hit]:
    """Its open MCP server, which needs no key as long as it is not used much."""
    call = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "web_search_exa", "arguments": {"query": words, "numResults": MOST}},
    }
    async with _client() as client:
        answer = await client.post(
            "https://mcp.exa.ai/mcp", json=call, headers={"Accept": "application/json, text/event-stream"}
        )
    if answer.status_code != 200:
        raise Refused(f"answered with the error {answer.status_code}")
    line = next((x[5:] for x in answer.text.splitlines() if x.startswith("data:")), answer.text)
    try:
        result = json.loads(line)["result"]
        text = "\n---\n".join(c["text"] for c in result["content"] if c["type"] == "text")
    except (ValueError, KeyError, TypeError) as error:
        raise Refused("gave an answer that could not be read") from error
    if result.get("isError"):
        raise Refused("did not search, perhaps because it was asked too often")
    return exa_text(text)


# In the order they are asked. SearXNG is there once it has an address (`web_searxng`), the others when `web_engines` names them.
ENGINES: dict[str, tuple[str, Callable[[str, str], Awaitable[list[Hit]]]]] = {
    "searxng": ("SearXNG", searxng),
    "duckduckgo": ("DuckDuckGo", duckduckgo),
    "exa": ("Exa", exa),
}
resting: dict[str, float] = {}


def _clean(hit: Hit) -> Hit:
    tree = _Tree()
    tree.feed(hit.about)
    return Hit(
        _inline(hit.title).strip()[:TITLE] or hit.url,
        hit.url,
        _inline(_plain(tree.root)).strip()[:ABOUT],
        hit.date,
    )


async def search(words: str, engines: list[str], address: str) -> tuple[str, list[Hit], list[str]]:
    """The name of the engine that answered, what it found, and why others did not. No name: none did."""
    why = []
    for id, (name, ask) in ENGINES.items():
        if not address if id == "searxng" else id not in engines:
            continue
        if resting.get(id, 0) > time.monotonic():
            why.append(f"{name} refused a moment ago and is left alone for a while")
            continue
        try:
            hits = await ask(words, address)
        except Refused as error:
            why.append(f"{name} {error}")
            if id != "searxng":  # The user's own can be put right at any time.
                resting[id] = time.monotonic() + REST
            continue
        except httpx2.HTTPError as error:
            why.append(f"{name} could not be reached ({type(error).__name__})")
            continue
        if good := [_clean(h) for h in hits if urlsplit(h.url).scheme in ("http", "https")][:MOST]:
            return name, good, why
        why.append(f"{name} found nothing")
    return "", [], why
