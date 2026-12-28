"""Searches the real web once and reads the first page found. Not part of the tests, which never reach the internet.

python scripts/dev/try_web.py "height of ben nevis" exa
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

from server import web_page, web_reach, web_search


async def main(words: str, *engines: str) -> None:
    name, hits, why = await web_search.search(words, list(engines) or ["duckduckgo"], "")
    print(f"{name or 'Nobody'} answered. {why or ''}")
    for hit in hits:
        print(f"- {hit.title} | {hit.url} | {hit.date} | {hit.about[:80]}")
    for hit in hits[:3]:
        try:
            page = web_page.read(await web_reach.get(hit.url))
            print(f"\n{page.title}: {len(page.text)} characters\n{page.text[:500]}")
        except web_reach.Unreachable as error:
            print(f"\n{hit.url}: {error}")


asyncio.run(main(*(sys.argv[1:] or ["height of ben nevis"])))
