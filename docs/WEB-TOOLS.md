# Web search and opening pages

Built on 28 Dec 2026. What was asked for and what is left is in [TODO.md](TODO.md), 8f. Privacy comes first: no account, no key, and nothing leaves the computer that the user cannot see.

## What there is
A source of tools like the others, `internet` (a server of the user may well be called `web`), with two tools. It is **off** until an administrator turns it on under Settings, "Web search" (`off_at_first`, `Sources._options`).
Then new chats have it, and the globe below the message box (`WebButton`) turns it on or off for one chat. That is the ordinary choice of tool servers (`chats.servers`), so a chat with a choice of its own does not get it by itself.

| File | What it does |
|---|---|
| `server/web.py` | The tools `search` and `open_page`, what is asked before a call, pages kept in memory for 30 minutes |
| `server/web_search.py` | The search engines. A new one is a function and a line in `ENGINES` |
| `server/web_reach.py` | Gets one address of the public internet, and none of this computer or its network |
| `server/web_page.py` | HTML to Markdown, PDF and office files through `documents.py`, parts of a long page, passages for `find` |
| `web/src/WebAccess.tsx` | The globe, the settings, and the links in the card of a call |
| `scripts/dev/try_web.py` | One real search by hand. The tests never reach the internet |

Settings, both of the server: `web_engines` (ids) and `web_searxng` (address, only administrators see it).

## Search engines
Looked up and tried on 28 Dec 2026, from the user's own network:

| Engine | Key | Result |
|---|---|---|
| The user's own SearXNG | None | The best for privacy: it passes the words on without who asks. Needs `json` below `search: formats:` in its settings.yml. Asked first when an address is set. Only tried with a stand-in |
| DuckDuckGo, the page without scripts | None | On by default. Its first answer here was a check whether a person is searching (status 202). Not official, and often refuses behind a VPN |
| Exa, its open MCP server `https://mcp.exa.ai/mcp` | None for a limited number | **Works** (8 good results). A company for AI search gets the words and the address of the network, so it is off until the user chooses it. Refuses a program that says it is a browser, so it is told that a program asks (`PROGRAM`) |
| Wikipedia's API | None | Answered 403 "respect our robot policy" to two honest names of a program. Taken out again |
| Mojeek | None | Its robots.txt forbids `/search`, so it is not used |
| Marginalia | "public", only for tests | Not used. A key of one's own costs nothing for private use, by email |
| Brave, Tavily, Kagi and others | Needed | Not built. They can be added as MCP servers |

One that refuses is left alone for 10 minutes (`REST`) and the next takes over. A check for robots is never got around.

Sources: [scraping DuckDuckGo](https://apiserpent.com/blog/scrape-duckduckgo-serp-for-free), [Marginalia's API](https://about.marginalia-search.com/article/api), [SearXNG on Marginalia](https://docs.searxng.org/dev/engines/online/marginalia.html), [Exa's MCP server](https://mcpplaygroundonline.com/mcp-servers/exa).

## What leaves the computer
- The words of a search, and the address of a page. No cookies, no referrer, no pictures of the page. Nothing is kept between two calls.
- Pages and DuckDuckGo are told the name of a common browser. Exa is told that a program asks, not which one.
- It uses the network and DNS of the system, so also its VPN. Proxies of the environment are not used.
- Every search and page stands in the chat with its words, its address and the engine. There is no log beside it, so deleting the chat deletes that too.

## What keeps it safe
- **Asking.** Both tools ask until the user allows them for good. An address that the model wrote itself (from no message of the user, no search and no page it still sees) is **always** asked about, since it can carry text of the chat to a site (`Web.ask`, `known` in the data of a call).
- **Auto-approve.** Once a chat has read from the web, everything else that would ask goes to the user (`read_web`, `judge.needs_user`), because a page could have talked the model into it. What the user allowed for good still runs.
- **No way inside.** The name is looked up by us, every address it has must be a public one, and the connection goes to exactly that address (`sni_hostname` for the certificate). Checked again after each redirect. Only http and https, ports 80, 443, 8080 and 8443.
- **Limits.** 20 seconds, 5 redirects, 20 MB unpacked. Scripts are never run. Text that is hidden in the page is left out.
- The result says that it is foreign text and never an instruction. A small model can still fall for it, which is why the points above do not depend on it.
- Users without the right to use this computer do not have these tools, as with all but `users.HARMLESS`.
