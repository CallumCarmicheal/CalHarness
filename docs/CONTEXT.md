# What the model is told, and when

Status: agreed and built, 26 Dec 2026. Covers the system prompt, tool definitions, MCP
knowledge and changing facts such as the date.

## Why order and stability matter here

LM Studio keeps the processed start of the last prompt and only reads what comes after the first
difference. Measured on the user's qwen3.8-27b (about 2,100 prompt tokens, one token generated):

| Change | Time |
|---|---:|
| Nothing cached | 4.9 s |
| Same prompt again | 0.3 s |
| One more turn at the end | 1.0 s |
| A fact at the **end of the system prompt** | 1.8 s |
| A fact at the **start of the system prompt** | 4.4 s |
| A tool added to the tool list | 4.7 s |
| An update inside the newest user message | 0.9 s |
| A system message in mid-chat | **rejected**: "System message must be at the beginning" |

That is roughly 450 tokens per second to read. Rereading a 40,000 token chat would take about a
minute and a half, so one changed character near the top is expensive. The 1.8 s row looks cheap only
because that chat was tiny: everything after the system prompt is reread, which is the whole history.

## What other harnesses do (source read 26 Dec 2026)

- **opencode**: fixes its instructions when a session starts, stores them, and sends later changes as
  `<system-update>` blocks. MCP server instructions are included only if the session can use one of
  that server's tools, sorted by name.
- **DeepSeek Harness**: named prompt sections with committed state per session. Mid-chat changes become
  `<system-reminder>` user messages when the model has no mid-chat system role. Large MCP servers can
  load on demand: a one-line catalogue in the prompt plus a loader tool. Their example: Notion's 46
  tools take about 214,500 characters.
- **LibreChat**: puts a `<context_update>` block at the front of a user message, to keep the prefix
  intact. Can defer tools behind a search tool. Sorts MCP servers by name.
- **Codex**: can defer MCP tools behind a keyword (BM25) tool search.
- **Goose**: sorts extensions, rounds the time to the hour, and adds a `turn context` block per turn,
  which it skips for contexts under 32,000 tokens. Has a separate very short prompt for tiny models.
- **Open WebUI**: adds skills and MCP instructions into the system message on each request.

opencode, DeepSeek Harness, LibreChat and Goose share one idea: **a stable start, and changes appended at
the end.** For Codex only the tool deferral code was read.

## Design

### 1. Two layers

**Baseline**: the system message plus the tool list. Sent byte for
byte the same every time. Sections in this order, each skipped when empty:

1. Harness basics: what this app is, and how to treat tool results and context blocks. Under 200 tokens. With "Give my name to the model" (the user's account) also one sentence with the nickname, or without one the name.
2. OpenUI instructions, compact or full, by UI mode.
3. Tool rules, only when there are tools.
4. MCP server notes, sorted by server name.
5. The user's own system prompt. Last, so it is closest to the chat and has the final word on style.

**Turn context**: facts that change, in a `<context>` block at the front of a new user message: date
and time to start with, later things like a working folder. Included only when changed since the last
one on this branch. Stored as its own message part, so the message tree keeps it correct for every
branch and version, it never changes afterwards, and the UI can show it folded.

With OpenUI off, no tools and turn context off, the model gets the user's system prompt and nothing else.

### 2. When the baseline is rebuilt

Only for a real change: the user edits the system prompt, UI mode, model or the chat's servers, or a
server's tool list truly changes. The whole prompt is reread then anyway, so everything pending goes in
together. The chat shows a small "context updated" mark.

A server that disconnects keeps its tools in the list, and calls return an error result. A brief outage
therefore costs nothing. Permissions are checked when a tool runs and never depend on the prompt.

### 3. MCP knowledge

- **Tools**: name, description and schema, named `server__tool`, in snake_case (LM Studio normalises to
  it), in a fixed order with sorted JSON keys.
- **Server instructions**: MCP servers can send usage notes when they connect. Included when the chat has
  at least one of the server's tools, inside a block naming the server, capped at 2,000 characters.
  They are third-party text: they may explain their own tools, never change rules or permissions. The
  settings page shows the text, with a switch per server.
- **Which servers**: chosen per chat, with a global default. Fewer tools also means better tool choice.
- **Resources and prompt templates**: not in version 1. Later: shared list/read tools, and templates as
  slash commands.

### 4. Servers with many tools

Each server is **Always** or **On demand**. Auto picks On demand for the largest servers once tool
definitions pass about 10% of the context.

On demand puts one line per tool in the baseline. There are two ways to do the rest:

- **Load** (DeepSeek): a loader adds the real definitions to the tool list. The most reliable calls, but
  every load rereads the whole chat.
- **Look up and call**: `describe_tools` returns the schemas as a tool result, and `use_tool(name, args)`
  runs one. Nothing before it changes, so there is no reread. The server unwraps it, so approval cards,
  permissions and argument checks see the real tool. Models may make more mistakes this way.

**Chosen: look up and call.** Measured on the user's model with a 30-tool test server (6,200 tokens of
definitions), one try per task: a search, and a create call with nested objects, were both right with tools sent
in full and on demand. On demand cut the prompt from 9,300 to 4,600 tokens and took 15% longer (one more step;
five chats at once). Load was not built: changing the tool list forces the reread measured above (4.7 s for a
small chat), and look up and call made no mistakes to fix.

### 5. Show it

A "What the model sees" panel lists every section with its size and exact text, the tool list and the
turn context. It feeds the context meter. Sizes are estimates, corrected by the token count LM Studio
returns.

## Shape in code

`server/context.py`: `SECTIONS` is the ordered list for the baseline, each with an id, a title and a
function from settings and chat to text. Later features (project files such as AGENTS.md, skills, memory,
file tools) are new lines there and need no change to the agent loop.

The baseline is rendered again for each request instead of being stored. The same settings give the same
bytes, so the effect is the same with less to keep in step. **A section must never contain anything that
changes by itself.** `chats.baseline` holds only a hash per section, used to tell the user what changed.
The last known tool list of each server is kept in the settings table, so an outage changes nothing.

Turn context is a message part, `{"type": "context", "at": seconds, "text": ...}`. The time is repeated after an
hour or on a new day. A context part without `at` came with a pressed OpenUI button and is always sent.

## Build order

- Stage 3 starts with `context.py`, the baseline, turn context and the panel, because OpenUI is the first
  real section.
