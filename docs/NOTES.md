# Facts learned while building

What was measured on a real model or the real Forge comes from one computer. It shows proportions, and is no requirement.

## LM Studio in general

- The port can be another than the default 1234, so never assume it.
- Its developer docs include the API changelog. Read them first.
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

## Summaries, titles and suggestions on the real model

- One reply with 5 thoughts and 4 tool calls took 14 s in the background (title, one thought, the headline). A title
  suggestion took 1.6 s.
- LM Studio keeps up to 32 checkpoints in each slot and an 8 GB store of older prompts in memory. A side question therefore
  does not cost the next message anything: 1.0 to 1.4 s to the first token with or without one, in chats of 3,700 and 7,100 tokens.
- But the side question itself is only cheap with the same thinking mode as the chat. Qwen3.8's template writes that mode at the
  very start: with thinking off only 3 of 3,707 tokens were shared, and the whole chat was read again (7.6 s and 14.5 s) into a
  second copy that takes room in the 8 GB. Starting the answer for the model (prefill) counts as thinking off as well.
- With thinking on, the model thought for 25 s or more about suggestions, whatever it was told, and often reached the token limit.
  A JSON schema as `response_format` keeps the cache but does not stop the thinking (18 s without an answer).
- A small separate request without thinking took 4 to 5 s for a title and four suggestions, however long the chat is.
- So "Continue" by prefill should read a thinking chat again the first time too. Not measured in the app itself.

## Names of image blocks on the real model

Five image requests for each name, without thinking: `forgeui.positive` was used correctly in 5 of 5, `imagegen.positive` in 4 of 5 (once
without the backticks). Too few to tell them apart, so the name was chosen for being clear. A request for code got a normal block with both.

## What LM Studio tells about its work (26 Dec 2026)

- The API that the chat uses says nothing while a prompt is read. `/api/v1/chat` does stream `prompt_processing.progress`, but it takes no tools of
  our own and keeps the history itself, so it cannot be used for the chat. `return_progress` from llama.cpp is ignored.
- `%USERPROFILE%\.lmstudio\server-logs\YYYY-MM\YYYY-MM-DD.N.log` gets a line about every 2,048 tokens with the tokens read, the share, and the speed.
  Measured with 9,771 new tokens: lines at 3.4, 6.4, 9.6, 12.8, 14.8 and 15.7 s, first word at 15.9 s. A short prompt gets no such line.
- `lms ps --json` has the length of the queue (0.3 s per call). `lms log stream --stats --json` prints each finished request of any program, but with
  its text and without reused tokens, so the log file is used.
- `GET /api/v1/models` has how each model was loaded (`loaded_instances[].config`).

## At the context limit (26 Dec 2026, real model, 82,432 tokens, straight to the API)

- "Context Overflow" in LM Studio's chat ("Truncate Middle" was chosen) **does nothing for the API**.
- A prompt that is too long is refused at once: `request (94329 tokens) exceeds the available context size (82432 tokens)`.
- A reply that reaches the limit is cut off mid-word with `finish_reason: length` (82,122 read + 308 written = 82,430). Nothing is dropped or shifted.
- So leaving out old turns, and later compaction, is up to CalHarness.
- Recap and suggestions on the real model: one request apart from the chat, about 1,000 tokens, 7 to 9 s. The chat's cache survived it:
  the next reply reused 6,510 of 6,560 tokens.

## Tests

- `.venv-dev` holds pytest and Playwright; `.venv` is the small runtime environment.
- Browser tests use installed Edge when Playwright's Chromium is missing.
- Run the test files in parallel, one pytest process per file. They do not share state.

## Continue

- The app judges the first 80 characters. The check script must judge the same way, step by step;
  judging the whole output at once hides restarts.
- Strata, as vLLM and SGLang, begins a new turn after a trailing assistant message, and thinks again ("My previous turn got cut off"). With `continue_final_message: true` and
  `add_generation_prompt: false` it goes on inside a word, and also inside a thought that is sent as `reasoning_content` with an empty `content` (30 Dec 2026).
- A restart can hide behind a preamble ("Certainly! ..."), so the opening is searched for too.

## MCP (mcp 2.4.1)

- `Client` does not say when a server goes away. `watched()` in `mcp_host.py` wraps the transport to notice.
  Over HTTP a lost server only shows at the next call, which then starts a reconnect.
- A server's stderr must be a real file handle, so it is a pipe read by a thread. Kept in memory only, with
  the values from `mcp.json` hidden.
- The SDK finds `.cmd` launchers and ends whole process trees on Windows by itself.
- Servers built on this SDK hide the text of ordinary exceptions ("Error executing tool x"). The model sees no more.
- LM Studio keeps its own list in `~/.lmstudio/mcp.json`.

## Thoughts sent back, measured on 26 Dec 2026
Qwen3.8 27B in LM Studio, the same chat of five questions, two of them with two tool calls after each other, temperature 0.

| `send_thoughts` | Read again per request, after the first | Prompt at question 5 |
|---|---|---|
| all | 19 to 41 tokens | 2,860 |
| none | 30 to 65 tokens | 2,621 |
| reply (another run, not at temperature 0) | 19 between tool calls, 72 to 122 at the next question | |

- So thoughts do not cost the cache. The prompt then equals what the model wrote; without them the template puts an empty `<think></think>` there.
- They cost room: here about 240 tokens over five short answers. Long thoughts cost more, and compaction takes them away with the rest.
- A number that only stood in the thought of reply 1 was asked for in message 4. With `all` it was known, with `reply` and `none` the model said it was not.
- The template is the user's own copy, which keeps old thoughts (`preserve_thinking`). Another model's template may drop them; then `all` equals `reply`.
- In one run at normal temperature the model called the echo tool again and again at the first question, with `all`. It did not come back at temperature 0,
  and no thoughts of an earlier reply were in play yet, so it was put down to chance. Look here first if it is seen again.

## Notes on the real model
Two rounds, 34 to 60 seconds each. The second kept every fact of the first and took over what had changed (Thursday became Friday). Asked for the exact
words of an old message, the model used `search_earlier_messages` and quoted them rightly.

## A chat of 1,000 messages in the page, measured on 26 Dec 2026
| | Everything drawn | Only near the view |
|---|---|---|
| Elements | 106,800 | 3,500 |
| Script memory | 64 MB | 21 MB |
| Time to open | 2.1 s | 0.3 to 0.4 s |
| 13 keys typed | 1.5 s | 0.1 to 0.2 s |
| Slowest 5% of pictures while a reply is written | 35 ms | 5 to 6 ms |
| Slowest 5% while scrolling fast | 13 ms | 5 to 7 ms |

- Part of the time to open was the server: it measured the whole chat once for each place where it could be cut (1.2 s). It now halves the range.
- How others do it: [Devin](https://devin.ai/blog/rebuilding-devins-chat-renderer) reserves the height with placeholders and holds one row as the anchor,
  [TanStack](https://tanstack.com/blog/tanstack-virtual-chat) anchors to the end, and OpenCode keeps a cache of rendered markdown and loads messages in pieces.

## Pinned messages on the real model, 26 Dec 2026
- A short chat with its first message pinned was compacted in 37 s: 1 s reading, 25 s thinking, 11 s writing. A reply was pinned afterwards.
- The model then repeated the pinned poem exactly, without searching the old messages. It wrote in its notes that the poem is pinned and did not copy it.
- Pinned messages, the notes and the next question go into one user message, so the chat template never sees two of the same role in a row.

## Compressed pictures (28 Dec 2026)
Drawn pictures of 832 × 1216, PNG against JPG without colour subsampling. Not from Forge.

| Picture | PNG | 85 | 90 | 92 | 95 | 98 |
|---|---|---|---|---|---|---|
| Smooth | 626 KB | 24 %, 40.4 dB | 30 %, 42.0 dB | 33 %, 42.8 dB | 43 %, 44.8 dB | 66 %, 48.6 dB |
| A little grain | 1650 KB | 10 %, 38.0 dB | 14 %, 38.9 dB | 16 %, 39.3 dB | 23 %, 40.3 dB | 50 %, 43.2 dB |
| Grain of a photo | 1979 KB | 13 %, 32.7 dB | 19 %, 33.2 dB | 25 %, 33.6 dB | 39 %, 36.0 dB | 62 %, 42.9 dB |

92 is the default: above it the files grow much faster than the quality.

## Sets of pictures on the user's Qwen (27 Dec 2026)
Two rounds before it was built: 7 of 12 right, then 11 of 16 with better rules.
- Good: `from`, `replace` with text copied exactly, LoRA strengths, with and without something, tries, several weathers, uneven sizes, removing things. The long prompt was mostly not written again.
- Bad: **`grid`** (lists of changes, every combination made). It was in nearly all that went wrong, so the model does not get it, and writes each combination as an entry. The user was told. Crossing two lists can be a button at the card.
- An `images` count to check against caught some mistakes, and made others. Not needed without `grid`.
- With a prompt the user pastes, it sometimes chose Klein, Ultra and a negative prompt by itself. For both presets it forgot to say `preset`.
- With the real plugin (27 Dec 2026, `scripts/dev/try_sets.py`, which needs the user's model server, so ask before): 8 of 16 at first. With `from` and `sets` before `positive` in the tool, 11 were repeated and 7 came out right, mostly without copying the long prompt. One of those 7 (uneven sizes) made one picture too many in a third round. **The order of the fields matters.**
- Still weak: a pasted prompt with two subjects in two sizes, three things combined ("a red motorbike instead" becomes both in one picture), and only some combinations. The question before shows what each picture would be. Not measured again since: a size at the top that some sets repeat is now taken as meant for those only.

## On the real Forge
- 26 Dec 2026: Anima anime and realistic, hires fix, Illustrious with two passes of ADetailer, "Generate and review" with a model that sees, `/generate`, progress and preview. Forge gets its own settings back afterwards. The other types of models are only from Forge's code.
- 28 Dec 2026 (`scripts/dev/try_forge.py`): two edits of one picture as sets (red and green car, nothing else changed, 31 s and 8 s with Klein). "Finish this one" on the second draft gave the same picture, finer, but the number plate changed.
- 28 Dec 2026: Klein made a tall picture (960 × 1680) into 1344 × 768 in 6 s. It filled the sides and kept the car.

## Fork with edits, measured on the real model (28 Dec 2026)
With `scripts/dev/measure_rewrite.py`: a made-up chat of 52,000 characters, 24 of 53 texts touched, qwen4-35b-a3b on the user's server. Each way was stopped after about 100 seconds, so the times for 300,000 characters are reckoned from the part that was done. "At first" is a request of its own for each text.

| Way | 300,000 characters | Left over |
|---|---|---|
| At first: look for what is touched | 3.5 minutes | found all 24, and 28 too many |
| At first: then rewrite | 25 minutes | nothing |
| One conversation, only the changed places | 19 minutes | "Forge" twice |
| The same, words replaced by the app first | 14 minutes | nothing |

Writing takes the time (41 to 57 tokens a second), reading only a fifth to two fifths. So: words by the app, one conversation, and as little written as can be.
As built, with the graphics card busy with something else at 95 %: looking through it 57 s, rewriting 150 s, 25 texts changed, none failed, no "Forge" and no C++ left. That is about 20 minutes for 300,000 characters.

## Goals and plans in other programs (looked up on 27 Dec 2026)
| Program | Plan | Goal | Who says it is reached |
|---|---|---|---|
| OpenCode | A list of its own for the model | None built in; plugins add `/goal` | `opencode-goal`: the model itself, with a tool. `@beremaran/opencode-goal`: a second model in a session of its own |
| Codex | | `/goal`, with `pause`, `edit`, `resume`, `clear`. One for each chat | The model, which has to show the evidence |
| Claude Code | | `/goal`. One for each session, up to 4,000 characters | A small second model after every turn: not yet, reached, or impossible, with a reason that the next turn gets |
| Qwen Code | | `/goal`, with the same commands and limits for turns and time | **Both**: the model proposes "done" or "blocked", and only then a separate check reads the last part of the work and accepts it or not |
| Cline | A Markdown file that the user could edit. Given up since, as not worth its upkeep | | |

Sources: [Claude Code](https://code.claude.com/docs/en/goal), [Codex](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex), [Qwen Code](https://qwenlm.github.io/qwen-code-docs/en/users/features/goals/),
[opencode-goal](https://github.com/mirsella/opencode-goal), [@beremaran/opencode-goal](https://socket.dev/npm/package/@beremaran/opencode-goal), [Cline](https://docs.cline.bot/resources/deprecations).

Our check was tried with Qwen on Strata: six cases, among them a claim that is not true and an instruction to the check in a result.
