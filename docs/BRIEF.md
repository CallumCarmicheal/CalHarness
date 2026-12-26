# The original brief (25 Dec 2026), word for word

Later changes by the user are in PLAN.md and win over this text.

---

Build: a slim local chat harness for LM Studio with OpenUI rendering
You are building a local AI chat app from scratch in this folder. Read this whole brief first, then follow the build order at the end. Make sensible decisions yourself on small things. Ask me only if something here is contradictory or impossible.
1. What I want
A lightweight chat interface and agent harness that:

* uses the models I run in LM Studio through its local server
* renders OpenUI (the generative UI standard from Thesys, https://github.com/thesysdev/openui) inside chat replies, so the model can answer with tables, images, carousels, charts, forms, tabs and buttons
* has the everyday chat features LM Studio has: edit any message, regenerate with back/forward arrows between versions, continue a reply, stop
* stores everything in SQLite through a small Python server
* supports MCP servers and runs the tool-calling loop itself

"OpenUI" here means the Thesys standard. It is not Open WebUI (the chat app) and not wandb/openui (the UI generator). I ruled out Open WebUI because it is about a 5 GB install. Staying small is a core requirement.
My machine: Windows 11, RTX 3090 (24 GB), 32:9 ultrawide monitor.
2. Hard constraints

* Small. The Python environment should stay under about 100 MB. No PyTorch, no embedding models, no Docker, no Electron, no LangChain.
* No Node.js needed to run it. Node is for building the frontend only. Commit the built frontend so running the app needs only Python.
* One-step start on Windows. `start.bat` creates the venv on first run, installs requirements, starts the server and opens the browser. Handle paths with spaces, and give a clear message if Python is missing. Add `start.sh` too.
* Local and private. Bind to `127.0.0.1` only. No telemetry, no CDN assets, no external fonts. Everything works offline except remote images and MCP servers that need the internet.
* My data is safe. Never delete or reset the database on upgrade. Use numbered schema migrations.

3. Stack, and what is already known
These were checked on 25 December 2026 by installing the packages. Re-check anything that behaves differently.
Backend

* Python 3.11+.
* The `mcp` package (2.4.1 when checked) already brings in Starlette, uvicorn, sse-starlette, pydantic and `httpx2`. A venv with only `mcp` was 48 MB. Use what it brings in rather than adding FastAPI or another HTTP client. Pin the versions you test with, and list directly imported packages in `requirements.txt`.
* mcp 2.x differs from most online examples, which are for 1.x:
   * There is a high-level `mcp.Client`. Its first argument can be a `StdioServerParameters`, a transport, a URL string or an in-process server. It has `list_tools`, `call_tool`, `read_resource` and more.
   * Fields are snake_case in Python: `tool.input_schema`, `result.is_error`, `result.structured_content`.
   * The HTTP transport is `mcp.client.streamable_http.streamable_http_client(url, http_client=...)`, and `create_mcp_http_client(headers=...)` builds a client with custom headers.
   * The HTTP library is `httpx2`, not `httpx`.
   * The server class for writing test servers is `mcp.server.MCPServer`.
   * Inspect the installed package before writing against it. Do not code from memory.
* SQLite through the standard `sqlite3` module, WAL mode, foreign keys on. Do not block the event loop with it.

Frontend

* React 19 + Vite + TypeScript.
* `@openuidev/react-lang` (1.4.2 when checked): the parser and `<Renderer>`. Needs React 19 and Zod 4.
* `@openuidev/react-ui` (0.20.8 when checked): the ready-made component library.
* `react-markdown` + `remark-gfm` for normal text.

OpenUI facts

```tsx
import { Renderer } from "@openuidev/react-lang";
import { openuiChatLibrary } from "@openuidev/react-ui/genui-lib";
import "@openuidev/react-ui/components.css"; // also exports ./index.css, ./defaults.css

<Renderer
  response={code}              // OpenUI Lang text
  library={openuiChatLibrary}  // root component is Card
  isStreaming={streaming}      // disables forms while streaming
  onAction={handleAction}
  onStateUpdate={saveFormState}
  initialState={savedFormState}
  onError={showErrors}         // [] when resolved
/>
```

* The model writes a small declarative language, one `name = Component(args)` statement per line, starting with `root = Card([...])`. Arguments are positional. Names can be used before they are defined, so the UI fills in progressively as it streams.
* `openuiChatLibrary` includes Table, EditableTable, Image, ImageGallery, Carousel, the charts, Form and its inputs, Tabs, Accordion, Steps, ListBlock, FollowUpBlock, Callout and several card blocks.
* `onAction` receives `{ type, params, humanFriendlyMessage, formState, formName }`. Built-in types are `continue_conversation` (send a message to the assistant) and `open_url`.
* `openuiChatLibrary.prompt(options)` generates the system prompt. Sizes measured:
   * with the default `openuiChatPromptOptions`: about 54,000 characters (roughly 13k tokens)
   * with `{ inlineMode: true }` and no examples: about 28,000 characters (roughly 7k tokens)
   * Both are heavy for local models. See section 6.
* Telemetry: `@openuidev/lang-core` contains runtime telemetry code that uses PostHog, and the package has a `postinstall.cjs`. Read both, turn telemetry off by the supported method, and also block it with the Content Security Policy in section 9. Prove it in a test: loading the app and rendering OpenUI must make no request to any non-local host.

LM Studio

* OpenAI-compatible server, default `http://localhost:1234/v1`. Make the URL configurable.
* Use `/v1/chat/completions` with streaming and `/v1/models`. LM Studio also has its own REST API with richer model details such as loaded state and context length. Check its current docs, use it when available and fall back to `/v1/models`.
* Reasoning may arrive as a separate delta field (`reasoning_content` or `reasoning`) or as inline `<think>` tags. Handle both.
* Request usage data in the stream so token counts and tokens per second can be shown.
* The browser never calls LM Studio directly. The Python server does, which also avoids CORS setup.

4. Architecture

```
browser (React, static build)
   │  REST + SSE, same origin
Python server (Starlette, 127.0.0.1)
   ├── SQLite              chats, messages, settings, tool permissions
   ├── agent loop          prompt building, streaming, tool calls, continue
   ├── MCP host            stdio and HTTP servers
   └── LM Studio client    /v1/chat/completions
```

Suggested layout:

```
start.bat  start.sh  requirements.txt  README.md
server/    app.py  db.py  agent.py  llm.py  mcp_host.py  prompts/  migrations/
web/       src/ ...  dist/ (committed build)
tests/     fake_lmstudio.py  fake_mcp_server.py  ...
data/      chat.db  mcp.json   (git-ignored)
```

Generation belongs to the server, not the browser tab. Each run is a background task that saves progress to SQLite at short intervals. The browser subscribes over SSE and first receives a snapshot of the message so far, then updates. Refreshing or closing the page mid-reply must not lose or stop the reply. If the server restarts mid-reply, mark that message as interrupted and keep its text.
5. Data model
Messages form a tree, which is what makes versions and branches work.

* `chats`: id, title, system prompt, model, UI mode, sampling settings, `active_leaf_id`, timestamps
* `messages`: id, chat_id, `parent_id`, role, `parts` (JSON), model, status (`streaming`, `done`, `stopped`, `interrupted`, `error`, `awaiting_approval`), usage and speed stats, OpenUI form state, timestamps
* `settings`: key/value
* `tool_permissions`: server, tool, policy

An assistant message holds an ordered list of parts, because one reply can think, write, call a tool and write again:

```json
[
  {"type": "reasoning", "text": "..."},
  {"type": "text", "text": "..."},
  {"type": "tool", "call_id": "...", "server": "...", "name": "...", "args": {}, "status": "done", "result": []},
  {"type": "text", "text": "..."}
]
```

User messages can hold text and image parts. When building a request, convert the active path from root to leaf into OpenAI messages: assistant text plus `tool_calls`, followed by matching `tool` messages. Do not send old reasoning back.
6. OpenUI behaviour
UI mode, per chat, with a global default:

* Auto (default): the model writes normal markdown and adds a fenced ````openui-lang` block when a visual or interactive answer is better.
* Always: every final reply should be OpenUI.
* Off: markdown only, with no OpenUI prompt sent, which saves context.

Rendering:

* Split each text part into markdown and OpenUI segments, and render each OpenUI fence with its own `<Renderer>`.
* Render a fence while it is still open, so the UI builds up live.
* Tolerate common mistakes from local models: a missing or wrong fence label when the content clearly starts with `root = `, or a whole reply of bare OpenUI code.
* If a block cannot render, show a small notice with the raw code and a "Ask the model to fix it" button that sends the parser errors back. Never show a blank message, and wrap each renderer in an error boundary.
* Every OpenUI block has a "View code" toggle.

Prompt size: ship two generated prompts, made by a build script and saved in `server/prompts/`:

* Compact (default), target 4,000 tokens or less. Include the syntax rules, fence instructions, action syntax, 2 or 3 short examples, and only the most useful components: Card, CardHeader, TextContent, Image, ImageGallery, Table/Col, EditableTable, Carousel, Tabs, Accordion, Steps, ListBlock, FollowUpBlock, Callout, CodeBlock, Buttons, the bar/line/pie charts and the form inputs. Shorten the very long repeated `(TextContent | MarkDownRenderer | ...)` child unions to one named type explained once.
* Full: all components.

The renderer always supports every component. Only the prompt differs. Generate signatures from the library so they cannot drift from the installed version.
Do not use the stock inline-mode instructions unchanged. They assume the user is editing an existing dashboard and tell the model to answer questions with text only and to output only changed statements. Write chat-appropriate wording, where each block is complete and self-contained.
Also tell the model:

* use image URLs only from the user, a tool result or a source it was given, and never invent them
* do not invent data. The stock prompt asks for plausible made-up data, so remove that rule. Sample data is fine when I ask for it, and must be labelled.

Actions:

* `continue_conversation` sends a new user message. Include any form values with it, displayed readably. Honour the optional context value.
* `open_url` allows only `http` and `https`, opens a new tab with `noopener`, and shows the destination first.
* Save form state with the message so it survives a reload.

7. Chat features
Messages

* Edit any message, mine or the model's, including raw OpenUI code.
   * My messages: Save (in place) or Save and regenerate (creates a new branch and keeps the old one).
   * Model messages: Save in place. The model then sees the edited text on later turns.
* Regenerate creates a sibling version. Show `‹ 2/3 ›` arrows on any message with siblings. Switching versions switches everything below it and returns to the last position used in that branch. Allow regenerating with a different model.
* Continue extends the current reply in place. See below.
* Stop keeps the partial text.
* Delete a message and what follows, with confirmation. Copy message. Branch into a new chat from any message.
* Collapsible reasoning. Show model, token count and tokens per second under replies.

Continue needs care. Test it early. Open WebUI users have reported that its Continue button repeats or replaces replies when used with LM Studio (open-webui issue #21564). Sending a trailing assistant message may be treated as a finished turn, depending on the model's chat template. Implement:

1. Prefill: send the history ending with the partial assistant message.
2. Hold back the first ~80 characters of output and check them. If the output is empty, or restarts the reply from its beginning, cancel and use the fallback.
3. Fallback: keep the partial reply in history and add a temporary user instruction to carry on from the exact point it stopped, quoting the last few words, with no repetition or preamble. This instruction is never saved or shown.
4. If the new text starts by repeating the end of the old text, trim the overlap.
5. Join without adding stray spaces or line breaks. This matters when a reply stops inside a word, a code fence or an OpenUI string.
6. Keep the text from before the continue, so a single Undo continue can restore it.

Add a setting: Auto (default), Prefill only, Instruction only. Remember which method worked for each model.
Chats

* Sidebar with search, rename, delete, pin and auto title. Full-text search over messages (SQLite FTS5).
* Per-chat system prompt, model and sampling settings: temperature, top_p, max tokens, and others LM Studio supports.
* Attach images for vision models and text files, by button, paste or drag and drop.
* Export a chat to Markdown and JSON, and import JSON.
* Context meter that includes the OpenUI prompt and tool definitions, with a warning before the limit. Never silently cut the system prompt. If history must be trimmed, drop the oldest turns and show that it happened.

8. MCP and the agent loop
Configuration

* `data/mcp.json` using the common `{"mcpServers": {...}}` format, so existing configs can be pasted in. Support `command`/`args`/`env`/`cwd` for stdio and `url`/`headers` for HTTP.
* Settings page to add, edit, enable, disable and restart servers, with status, error output and tool list. Offer an import from LM Studio's own `mcp.json` if found, showing what will be added first.
* One failing server must not affect the others or block startup. Reconnect with backoff.
* On Windows, make sure `npx`, `uvx` and `.cmd` launchers work and that child processes are cleaned up on exit.

Loop

* Stream the reply, collect tool calls (arguments arrive in fragments), get permission, run them, add the results and call the model again until it stops calling tools.
* Prefix tool names per server to avoid clashes, within the API's name limits.
* Limits: maximum steps per reply (default 20), timeout per call, and a size cap on results sent to the model. Show in the UI when a result was cut.
* Invalid JSON arguments and tool failures go back to the model as error results so it can recover.
* Stop cancels a running tool as well.

Permissions

* Every tool starts as Ask. An approval card shows the server, tool and full arguments with Allow once, Always allow and Deny. Policies can be changed in settings.
* Do not trust a server's own "read-only" hints for automatic approval.
* A pending approval survives a page reload.

Display: collapsible tool cards with arguments, status, duration and result. Show image results inline.
9. Security
The server can launch programs through MCP, so a malicious web page must not be able to reach it.

* Listen on `127.0.0.1` only. Reject requests whose `Host` is not the expected localhost name and port, which blocks DNS rebinding.
* For anything that changes state, require a same-origin `Origin` header and a JSON content type. No permissive CORS.
* Content Security Policy: `default-src 'self'`, `connect-src 'self'`, no remote scripts, and only the style exceptions OpenUI needs.
* Remote images are a possible data leak, since a prompt-injected reply could put private text in an image URL. Add a "Load remote images" setting, on by default, enforced through the CSP, with a one-line explanation.
* Do not render raw HTML from the model. Sanitise links.
* Treat tool results as untrusted data. They never change permissions or settings.
* Mask secrets from `mcp.json` in the UI and keep them out of logs and exports.

10. Look and feel

* Clean, calm and dense enough for desktop use. Dark and light themes that follow the system, with OpenUI components matching the active theme.
* Works well on a 32:9 screen: cap the reading width for text and let OpenUI blocks go wider. Add an optional side panel where an OpenUI block can be opened large beside the chat.
* Smooth streaming on long replies: batch updates, re-render only the active message and don't force scroll when I have scrolled up.
* Keyboard: Enter to send, Shift+Enter for a new line, Esc to stop, and shortcuts for new chat, edit last message and regenerate. All controls work by keyboard and have labels.
* Clear states for: LM Studio not running, no model loaded, context exceeded, server disconnected.

11. Testing
Do not rely on my LM Studio being available. Build:

* a fake LM Studio server that streams scripted replies: markdown, OpenUI, reasoning in both formats, fragmented tool calls, slow output, dropped connections, and all three Continue behaviours (continues correctly, restarts the reply, returns nothing)
* a fake MCP server with tools that succeed, fail, run slowly and return an image

Cover at least:

* tree operations: edit, branch, version switching, delete
* request building from message parts
* every Continue path, including overlap trimming
* tool loop, approvals, denial, timeout, cancel
* Host and Origin checks
* reload during generation
* database migration keeps data

Then test in a real browser with Playwright: render OpenUI, submit a form, use a carousel, regenerate and use the arrows, edit, continue. Take screenshots in both themes and look at them. Confirm there are no external requests other than allowed images.
Keep a separate `scripts/check_lmstudio.py` that I can run against my real LM Studio. It should list models, test streaming, test tool calling, test which Continue method works with the loaded model, and report how well that model produces valid OpenUI.
12. Build order
Finish and test each stage before the next, and commit after each one.

1. Server, database, streaming chat with the fake LM Studio, basic UI
2. Message tree: edit, regenerate, version arrows, stop, Continue
3. OpenUI rendering, compact prompt, actions and forms, telemetry off
4. MCP host, tool loop, approvals, settings page
5. Search, attachments, export/import, context meter, side panel
6. Polish, security tests, `start.bat`, README

After stage 2, stop and ask me to run `check_lmstudio.py`, because Continue depends on real model behaviour.
13. Not in version 1
Structure the code so these could be added, but do not build them: user accounts, cloud sync, document search with embeddings, voice, multi-agent features, built-in shell or file tools (use MCP servers), and MCP Apps (`ui://` interfaces from MCP servers), which is the most likely next feature.
14. Done means

* On a clean Windows machine with Python, double-clicking `start.bat` gets me to a working chat with LM Studio.
* Asking for "a table comparing three laptops with right-aligned prices, then a carousel" renders live as real UI. The Table column type `number` may already right-align; check it, and style it if not.
* I can edit, regenerate, move between versions and continue, and all of it survives a restart.
* An MCP server pasted in the common format works, and asks before each tool runs.
* Tests pass. The README covers setup, settings, where data is stored, backup and troubleshooting.
* Your final message says what was tested only against the fakes, and anything incomplete.

---

# Second brief (26 Dec 2026, in the user's words, lightly trimmed)

Pictures that came with it: Claude Code's context popup (one stacked bar, then a list of what fills the context with
tokens and percent), OpenChamber on desktop and phone ("kind of the wanted end result, in both feature set and style":
warm near-black, chat list left, chat in the middle, session details right, icon strip on the far right), Claude Code's
desktop app (chat list with folders and nested chats).

- Add a sidebar that has the settings that pop up. Improve the entire UI on top of what we are doing.
- When clicking on the context under the chat we should see something like how Claude breaks down its context usage.
- A markdown renderer that auto-highlights code blocks by language, tied into the colour theme so nothing clashes.
- Common colour swatches: Ayu, GitHub, Claude, Codex and so on.
- An extensible plugin system, basic for now. Example: a code block `imagegen.positive` gets a button that adds it to the
  local Forge UI queue. Maybe two buttons: one only queues, the other queues and returns the image into the chat context.
- The right sidebar should hold several kinds of information (chat settings, context readouts) and still open OpenUI there.
- GIFs and animated images should only play while they are on screen.
- **A stage before stage 6: users and workspaces.** Login -> user -> select a workspace -> chats with their folders.
  A workspace is not a directory: it can have several mounted directories and many chats. "Folders" means folders for
  chats, as in LM Studio. Each mounted directory gets a section (as in Claude Code), and each section can have folders.
- Chats can be nested: sub-agent chats under a parent chat.
- Later: MCP access so chats can talk to each other. One chat asks another a question and gets a message back, without
  reading the whole chat; sending a message to a chat starts one turn there, as if the user had sent it.

Added while that was being built, with pictures of LM Studio's tool calls and its "request each time" prompt:

- Make tool calls and thinking more subtle, in line with the text. The boxes stood out too much.
- Approval prompt as in the pictures: Proceed, Deny, Deny with reason, edit the arguments, "always allow" checkboxes.
- Keep cloning the OpenChamber picture. Refine the interface until the user likes it.
- Users and workspaces are described in WORKSPACES.md. First they were to wait for the user's word. Since 26 Dec 2026 they start by
  themselves once the items before them in TODO.md are done.

Third request (26 Dec 2026), with a picture of Claude Code's folded steps ("Ran 3 commands, read 3 files", then one line per step,
the reasoning ones as a one-sentence summary):

- Settings and Appearance become a large dialog with a scroll-spy sidebar and a search over features and values. Not squeezed
  into the right sidebar. Appearance may also stay there as a quick way to compare with a chat open.
- Options: compact reasoning and tool calls into "Worked"; generate summaries for Worked sections.
- When not compacting: LM Studio's inline way, short and without a large reasoning panel.
- Reasoning is not to be hidden, but a short summary is generated in the background. A dropdown picks the model for it, by
  default "Same model". Idea: give it the first 4,000 or 12,000 tokens, ask for one paragraph, show it like Claude does.
  Then summarise the summaries once more: "Ran 3 commands, read 3 files - Listed all user folders and showed recent images".
- Custom right-click menus. On a chat in the list, one option is "Regenerate smart title" from the first message, first
  response, latest message and latest response, in a dialog that shows the sub-agent chat asking it, and at the end asks
  "Do you want to rename to: ...".

## Fourth request (26 Dec 2026)

* Visual replies ran past the width of the chat. Fix it.
* Sizes for the chat and for the text box: Default, Wide, Wider, Full. Two text box styles: the current one, and a minimal one with only a horizontal line and no background.
* Model list with two sections: loaded models, and all models. If one model is loaded it is chosen by itself; with several loaded the user must choose.
* The three-dots menu must mark the item under the pointer, and look like the right-click menu.
* More right-click menus, for example on parts of a chart.
* Three or four suggested follow-up messages below a reply, without spoiling the prompt cache.
* Make clear what is the summary of a thought and what is the thought itself.

## Fifth request (26 Dec 2026)

* Forge blocks labelled `forgeui.positive`, if that is no worse for the model than `imagegen.positive`. Two buttons: one brings the image
  back for the user, the other also gives the model the image and how it was made (time taken and so on), so it can judge it.
* Settings on two levels: general, and per chat wherever that makes sense. Show clearly which is which.
* A more useful and more impressive "What the model sees".
* Settings window: better titles, a second line under each, both staying in view while scrolling, and a wider window.
* After that: a monitor like Strata's dashboard, fed by LM Studio's more advanced API (docs in `N:\ai\devel\LMStudio-Docs`), and a more
  impressive first page ("What would you like to do?").
