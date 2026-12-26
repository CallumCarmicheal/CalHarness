# Architecture and decisions

## Backend: Python (decided 25 Dec 2026)

The user left the language open. Python was chosen because it is on their PATH and Node is
not, so running the app needs nothing new. The venv with `mcp` is about 69 MB (limit 100).
Node is build-only: pnpm downloads the pinned version named in `web/package.json`.

## Tools (extension point)

The agent loop never talks to MCP. It asks *sources*, which list tools and run calls:

- `server/tools.py`: the `Source` protocol, API names, and `Toolbox`, which is what one chat can use.
- `server/builtin.py`: sources that are part of the app. **To add file reading or commands, write a class with
  `id`, `title`, `tools()`, `notes()` and `call()` and list it in `server/sources.py`.** Nothing else changes.
- `server/mcp_host.py`: one source per MCP server, each in its own task with its own restarts.
- `server/mcp_config.py`: reads and writes `data/mcp.json`, masks its secrets and puts them back on save.

Permissions, timeouts, result caps and approval cards live in `server/agent.py`, above all sources. A tool a
source raises `ToolError` for is reported to the model. Images from tools are saved in `data/media`, named by
content hash, so messages hold only an address.

A tool call is a message part: `args` is what the model sent (and is sent back as such), `input` is what the
real tool gets; they differ for `use_tool`. `step` groups calls made together. The app makes its own call ids,
since servers may repeat theirs. Tools set to Never are not offered to the model at all.

## Local images

- The model needs real file names, so a built-in `list_images` tool lists a folder.
- The server exposes images through a same-origin endpoint, only from folders the user has
  allowed. Resolve the real path before checking it (blocks `..`, symlinks, junctions).
- Raster formats only, by extension, sent with `nosniff`. No SVG. Paths outside the allowed folders are refused
  as text, before anything opens them: opening a network path can already send Windows credentials.
- Allowed folders are a setting. The default is the real Pictures folder, read from the registry on Windows.
- Reject cross-site requests to that endpoint, since it is a GET.
- The OpenUI renderer rewrites local paths to that endpoint; the model never builds URLs.

## OpenUI in the browser

- `segments.ts` splits a reply into markdown and blocks. `OpenUIBlock.tsx` renders one block and owns its errors,
  form values, links and images. It loads on demand, being most of the app's code.
- `openuiLibrary.tsx` overrides the stock Table, which ignores a column's `number` type.
- Local paths are rewritten in the code text, so every component that takes an image works.
- While a reply streams, a half-written address is blanked, or the browser would request it.
- Form values are saved per message under `"<part>.<segment>"`. Buttons send the form's labels, not field names.
- The app's base CSS excludes `[class*="openui-"]`, because OpenUI relies on browser defaults for some properties.

## Files, search and long chats

- `server/attachments.py`: an uploaded image goes to `data/media`; a text file is stored in the message itself
  (part `{"type": "file", "name", "text"}`). The page shrinks images to 2048 px and turns other types into PNG first.
  Images no message uses any more are removed at the next start, once a day old.
- `server/search.py` with `004_search.sql`: a trigram index, kept current by triggers when a message is finished.
- `server/transfer.py`: export and import. An imported file is untrusted: every field is checked or dropped, ids are
  new, and it never carries tool choices or permissions. Known secrets are masked in exports.
- `context.fit()` leaves out the oldest turns when a request would not fit. It cuts to 60% of the room and keeps
  that cut in later replies (`usage.left_out`), because each new cut makes the model reread everything. The
  system prompt, tools and newest question are never cut.
- Sizes are estimates, corrected by the last real count from LM Studio (`context.scale`).
- `SidePanel.tsx` moves a block instead of copying it, so a form exists once.

## Security rules

- Bind to 127.0.0.1. Check `Host`. State changes need same-origin `Origin` + JSON.
- CSP `default-src 'self'`, `connect-src 'self'`.
- Tool results are untrusted data and never change permissions or settings.

## Git

No AI attribution in commits, ever. A global hook enforces it; never bypass it.
