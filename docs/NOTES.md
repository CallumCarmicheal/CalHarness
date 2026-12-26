# Facts learned while building

## The user's LM Studio

- Address: `http://127.0.0.1:1652/v1` (not the default port 1234).
- Local copy of the docs: `N:\ai\devel\LMStudio-Docs\1_developer`. Read this first; it includes
  the API changelog.
- Models mostly have reasoning on by default, which matters for Continue and token limits.

## LM Studio API

- `GET /api/v1/models` gives `loaded_instances[].config.context_length` and `capabilities`
  (`vision`, `trained_for_tool_use`, `reasoning`). Fallback: `/v1/models`.
- `stream_options.include_usage` works since 0.3.18. Reasoning arrives as `reasoning_content`
  or `reasoning`, depending on the model.
- LM Studio normalises tool names (snake_case), so generated tool names must already be snake_case.
- API tokens are optional (`0_core/authentication.mdx`). Not supported by CalHarness yet:
  add a masked token setting in stage 4 with the other secrets.
- Naming a model that is not loaded makes LM Studio load it.

- Unloading a model mid-reply gives "Model unloaded by user or API request.", then "Model is unloaded."

### Real-model results (26 Dec 2026, qwen3.8-27b q4_k_s, 82k context, 4 at a time, 9 min)

- Streaming, usage and separate reasoning work. 18.8 tokens per second alone.
- Tool calling works, including using the result.
- Prefill never restarted or came back empty (3 of 3), so it is right as the first method.
- Instruction also carried on (3 of 3) but **drops the space between words** ("patient|eye"). It matters
  only for models where prefill fails. Idea to test: have the model repeat the last few words, then trim
  the overlap, which `join()` already does.
- The compact prompt gave valid OpenUI for table, carousel, form, and chart in tabs, and plain text for a
  plain question (5 of 5).
- Models may write single-quoted strings. The real parser accepts them.

- The user's Qwen template rejects a system message anywhere but first. Prompt cache timings: CONTEXT.md.
- LM Studio's chat completions reported no `cached_tokens`; judge caching by time.

## OpenUI (react-lang 1.4.2, react-ui 0.20.8)

- `@openuidev/lang-core` sends an install-time telemetry ping from `postinstall.cjs`. pnpm never
  runs it (`allowBuilds: false` in `web/pnpm-workspace.yaml`). Runtime telemetry is opt-in and
  never runs in browsers. Set `OPENUI_TELEMETRY_DISABLED=1` when running build scripts.
- Theme: set `data-openui-theme="light|dark"` on `<html>`; without it, it follows the system.
  The app's own CSS uses the same attribute.
- `pnpm prompts` regenerates `server/prompts/`. `{{MODE}}` in them is replaced per UI mode.
- 26 Dec 2026, real model through the real app: table with carousel, carousel of three local files given as
  Windows paths, and a form were all right the first time. Three cold chats at once took 280 s in all, with
  about 34 s to the first token and 6 to 10 tokens per second each.
- The model cannot find file names by itself until `list_images` exists (stage 4).
- `scripts/openui_lint.py` is a structural check only. The browser uses the real parser.

## Titles and images in tool results (26 Dec 2026, real model)

- LM Studio accepts a content list with images in a `tool` message, and the model sees them.
- `reasoning_effort: "none"` turns thinking off for a request: a title took 4 s and 5 tokens, against 15 s and 228.
  Models that allow it list `off` in `capabilities.reasoning.allowed_options`.
- Asked for "the one with a house", the model listed 3 meaninglessly named images, viewed them and showed the right one.

## Animated images (26 Dec 2026, Edge)

- The browser already stops a GIF that is scrolled out of view, in the page and in a scrolling box like our chat: 12 frames
  decoded in 1.5 s on screen, 0 when scrolled away or never shown. So the app does nothing itself. Measured on a 900x600 GIF.

## Summaries on the real model

- One reply with 5 thoughts and 4 tool calls took 14 s in the background (title, one thought, the headline). A title
  suggestion took 1.6 s.
- They are other prompts than the chat. LM Studio had 4 slots, so they should not push the chat out of its cache. With a
  single slot they may, and the next message would be read again from the start. Not measured.

## Tests

- `.venv-dev` holds pytest and Playwright; `.venv` is the small runtime environment.
- Browser tests use installed Edge when Playwright's Chromium is missing.
- Run the test files in parallel, one pytest process per file. They do not share state.

## Continue

- The app judges the first 80 characters. The check script must judge the same way, step by step;
  judging the whole output at once hides restarts.
- A restart can hide behind a preamble ("Certainly! ..."), so the opening is searched for too.

## MCP (mcp 2.4.1)

- `Client` does not say when a server goes away. `watched()` in `mcp_host.py` wraps the transport to notice.
  Over HTTP a lost server only shows at the next call, which then starts a reconnect.
- A server's stderr must be a real file handle, so it is a pipe read by a thread. Kept in memory only, with
  the values from `mcp.json` hidden.
- The SDK finds `.cmd` launchers and ends whole process trees on Windows by itself.
- Servers built on this SDK hide the text of ordinary exceptions ("Error executing tool x"). The model sees no more.
- LM Studio keeps its own list in `~/.lmstudio/mcp.json`.
