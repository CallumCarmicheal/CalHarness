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

## Look and settings

- `appearance.ts` holds every option on the Appearance page, checks saved values, and turns them into CSS variables.
  To add an option: a field there, a control in `AppearancePage.tsx`, and a variable or `data-` attribute used by `styles.css`.
- `themes.ts` has ten colours for each side of a theme. `colours()` works out all others and moves text and code colours
  until they can be read on every surface, so an odd accent cannot make text vanish. `themes.test.ts` checks every theme.
- The theme `own` takes four colours per side from `appearance.own`, and `darkTheme` replaces the theme on the dark side. `ColourPicker.tsx` is the only way to choose a colour: a wheel in a
  popover, with the colours the user keeps (`appearance.colours`). Patterns behind the chat are CSS on `main`, by `data-backdrop`.
  Code (`Code.tsx`, `highlight.ts`), OpenUI's CodeBlock and its charts (`look.ts`) take their colours from the same place.
- The accent can go round the wheel (`rainbow.ts`): every tenth degree is made readable for the theme, what lies between is mixed, and the variables are set on the page. Light behind the chat that
  follows the mouse is `Follow.tsx`. A live view is a frame and keeps the mouse for itself, so `live.html` reports where it is and `LiveBlock` passes that on as `mouse-in-frame`. Both stand still without animations, and the rainbow while the page is hidden.
- `SectionNav.tsx` shows where the reader is in a view of the sidebar. It reads `data-section` and `data-part` off the page, so a view only needs `Group` and `Part`.
- The right sidebar is `Inspector.tsx`. A new view is a line in `VIEWS`, and what it shows in `App.tsx`. A visual reply opened
  beside the chat uses the same place. Dialogs are for the settings, confirming, large pictures, new titles and "What the model sees".
- The first line of tool calls and thinking is plain text with no box. In finished replies `Steps.tsx` puts several of
  them on one "Worked" line; Appearance can turn that off.
- OpenUI writes font and size into each text token, so `openuiText()` rewrites them from OpenUI's own stylesheet.
- The settings are saved on the server (`appearance`), and copied to the browser so the page does not flash at start.
- The user's own CSS is applied last. `/?safe` leaves it out.
- Grid columns that hold text are `minmax(0, 1fr)`. A plain `1fr` or `auto` grows with a long line, which is how the
  Tools dialog came to scroll sideways. `test_browser_look.py` checks the dialogs for this.

## Titles, thinking time, images for the model, edited results

- `titles.py`: after a reply, the title is asked for as described under "Background questions". The question and answer are
  not saved. A new message cancels a title in progress; it is tried again after the next reply, up to 6 messages.
  `chats.title_auto`: 1 no title, 2 first message used as the title, 0 named by the user or the model.
- A reasoning part has `seconds` once it is finished.
- Images from any tool go to the model inside the tool result, at most 1024 px (`pictures.py`), and are sent the same way
  every time so the cache stays valid. `view_images` is only offered to models that can see.
- The user can edit a tool result. The part keeps the first real one in `original`. The model only gets the edit.

## Asking before a tool runs

- The answer is `once`, `always_chat` (this tool, in this chat), `always` (this tool, in every chat), `always_server` (every tool that server has now) or `deny`, with an optional reason
  for the model. `always_server` writes one permission per tool, so a tool the server adds later still asks, and a blocked
  tool stays blocked. All of them can be changed in the Tools view.
- Edited arguments count for that one call. `args` keeps what the model sent, `input` what ran, `changed` marks it, and the
  result tells the model, so it does not build on something that never happened.
- Ctrl+Enter proceeds and `Ctrl+.` denies (Windows opens the Start menu on Ctrl+Esc, which LM Studio shows). Neither
  works while a message is being typed, so a message cannot approve a tool by accident.

## Plugins

Pictures the user attached have numbers as names, `img:1`, given in `tags.number` when the message is stored (`tags.give` does it for older chats). A plugin's job can work with pictures of the chat: `tags.pictures` turns names into files, and refuses everything else.
See PLUGINS.md. `server/plugins.py` loads them, results live in `messages.extras`, and `Code.tsx` shows the buttons.

**Cards as data**: `GET /api/messages/{id}/panels` gives the cards of a reply without React, for the terminal (TUI-PLUGINS.md). `server/panels.py` has the shapes and checks what comes in, `server/cards.py` finds the cards, runs `panel` and `press` of the plugin and keeps changes in the same `form_state` as the page, under the same block ids (`block_id` here, `blockId` in `pluginUi.ts`). A press starts the job through `Plugins.component`, as the page does. Forge's cards for images and edits are worked out twice, in `ui.js` and in `plugin.py`: change both, `tests/test_forge_panel.py` compares what they start.

**Pages of plugins** (`server/pages.py`): `GET /api/chats/{id}/pages/{plugin}/{page}?path=…`, the same for workspaces, with `PATCH` and `POST …/press`. The same elements and checks as cards, but the plugin has `page` and `press_page`, and what was changed is in `chat_pages` or `workspace_pages` (migration 054), which go with the chat or workspace.

**Ids and tags**: each result has a `tag`, such as `forge:fox-snow-2`: the plugin, the name of its prompt and a number that this name never had in the chat (`tags.new`, table `picture_numbers`). Each picture in it has a number of its own behind that, `forge:fox-snow-2.1`, also when there is only one. One more start at the same card goes on there: after `forge:fox-snow-2.1` comes `forge:fox-snow-2.2`, which is then the `tag` of that result (same message, `source` and name, see `tags.new`; `numbers_of` counts from there). Numbers are kept when it starts, as many as the plugin's `prepare` says in `job.many`. That is what the page writes, and the short form still means what the first start made. `#forge:fox-snow-2` in a message adds a `context` part with `tag`, `images` and `ids`
(`tags.parts`). `build_messages` sends those pictures only when nothing else in the request brings them, so this is right for every request, also after compaction or when the oldest messages are left out. A picture that is still being made puts a `made`
part with `ref` in the queue, only to wait for it: when the message is sent, its text is read again.

**Quotes**: a message sent from a card or a button holds a `context` part with `about`: the message, the title, the start of the text, and the last picture made from it (`store.quote`). `Quoted.tsx` shows it above the message and
goes back to the element with that `data-card`. The model gets the part's text only. Branches and imports have new ids, which `store.relinked` puts in. Older messages without `about` lead to the reply above them.

## Security rules

- Bind to 127.0.0.1. Check `Host`. State changes need same-origin `Origin` + JSON.
- CSP `default-src 'self'`, `connect-src 'self'`.
- Tool results are untrusted data and never change permissions or settings.

## Git

No AI attribution in commits, ever. A global hook enforces it; never bypass it.

## Background questions

- `background.py` asks a model small things outside the chat: titles and summaries. One task per chat, started after a
  finished reply, title first. A new reply in that chat cancels it, see "Work that was cut off" below.
- `_ask_about()` picks how titles and `suggestions.py` ask about a chat. A chat without thinking gets one more question at its end,
  which reuses the cache. A chat with thinking is asked apart: a small request with a few messages and thinking off. NOTES.md
  has the measurements behind this. Suggestions are saved in `messages.suggestions` and shown below the last reply only.
- `summaries.py` holds the prompts. Each thought longer than `summary_min` (240 characters) gets `summary` on its part. A run of steps
  with a tool in it gets `worked: {text, steps}` on its first part, which only counts while the run has that many steps.
- Only thoughts, tool names and arguments are read, never tool results. Summaries are never sent back with the chat.
- `summary_model` empty means the model that wrote the reply. `summary_tokens` is how much of a thought is read: three
  quarters from its start and one from its end, and never more than half of the model's context.
- `POST /api/chats/{id}/suggest-title` streams the side chat for a new title and saves nothing. The page renames after
  the user says yes. `POST /api/messages/{id}/summarise` makes the summaries of one reply again.


### Work that was cut off
- `chat_work` has a row for everything a chat still lacks: `title`, `suggest`, `summaries` of one reply, `all` for a whole chat, and `redo` for what the user asked for by hand. Rows are
  written after a reply, before the work starts, and each goes when its work is done. So whatever ends the work, it is known what is left.
- `Background._loop` goes on with it after a quiet minute, one chat after another. It asks apart from the chat and only a model that is loaded. A reply in any chat stops it
  (`make_way`). What the user stopped (`later`) goes to the end of the line and waits for ten quiet minutes. After three failures it waits for the user.

## Tasks
- `server/tasks.py` holds no work of its own. `GET /api/tasks` asks the parts of the app how they stand: replies, notes of compaction, `chat_work`, the Library (`Describer.lacking`),
  jobs of plugins and queues, with the reason in words. `POST /api/tasks {id, do}` passes on `start`, `stop` or `drop`, for one or for `all`. What is finished is only in memory.
- Everyone sees the work of chats they see and of their own Library. For others it is "other work".
- For the Library, `library_later` (stopped, so last) and `library_held` (left out) are lists in the settings table.
- `Alerts.tsx` lists the chats whose reply waits for the user, from `waits_for`, `waits_as` and `waits_text` in the list of chats.

## Settings window and menus

- `SettingsDialog.tsx` shows every `Group`. A new group needs its title in `SECTIONS`; a new setting in a group needs
  nothing: the search reads labels, hints, choices and values from the page itself, except passwords.
- Settings save on change, text and numbers when the field is left. Invalid values are not sent.
- The sidebar's Appearance view reuses `AppearanceGroups` and `StepsSettings`, so both places always match.
- `ContextMenu.tsx`: call the function from `MenuContext` with the event and the items. The browser's own menu stays for
  links, pictures, fields and selected text, and with Shift held.
- **Press and hold** on a touch screen opens the same menus. `hold.ts` sends the `contextmenu` event itself, since iPhones have none and Android sends it at its own time, so no component has to know of it. The press is no click, and
  scrolling and dragging still work. Holding a message opens its menu, so marking text is an entry there ("Mark this text").
- Every menu, also those of buttons, is a `ContextMenu`. `dataMenu.ts` has the ones for tables, charts and all other parts of a visual reply. Charts are matched by the order in which the library draws them, which for slices is by size. `openuiLibrary.tsx`
  wraps every OpenUI component whose name ends in "Chart", so its data comes from what the model wrote. What is under the pointer
  is found by colour: each mark has the colour of its series, in the order of the data.
- `ModelPicker.tsx` is the list of models. With no chosen model, page and server use the same rule: the default model, the one that
  answered last in this chat if it is loaded, or the only loaded one. If that leaves several, the page asks before it sends.

## Whose setting it is

`config.py` says it once for each key: what is in `SERVER_LEVEL` there is once and only administrators change it, `appearance` has its own way (`Users.appearance`, `workspace_looks`), and every other one
is the user's (`USER_LEVEL`). The table `settings` holds those of the server and, for the user's ones, what everyone starts with. `user_settings` holds only what a user set. A new setting is the user's until it is
put into `SERVER_LEVEL`; `web/src/settingKeys.ts` has the same list with a name and a section for each, and `tests/test_user_settings.py` compares them and this table.

| Whose | Settings |
| --- | --- |
| Server: model server | `lmstudio_url` `lmstudio_token` `load_options` `model_rules` `load_by` |
| Server: judge of tool calls | `judge_url` `judge_key` `judge_model` `judge_threshold` `judge_llm` `judge_rules` `judge_advice` |
| Server: what it is called | `title` `public_title` `titles_linked` |
| Server: files and the computer | `image_folders` `web_engines` `web_searxng` `undo_mb` `auto_update` `update_channel` `delete_unused_files` `library_summaries` `library_idle` `compress_pictures` `compress_after` `compress_quality` |
| Server: the rest | `answer_limits` `monitor_log` `monitor_seconds` `energy_price` `energy_currency` `registration` `show_looks` `setting_access` |
| User, and each chat | `default_model` `system_prompt` `language` `language_2` `sampling` `reasoning_effort` `ui_mode` `live_html` `openui_prompt` `turn_context` `project_notes` `memory_budget` `send_thoughts` `continue_mode` `during_reply` `suggestions` `summaries` `summary_model` `summary_tokens` `summary_min` `compact` `compact_at` `max_steps` `agent_steps` `agents_at_once` `goal_turns` `goal_minutes` `goal_check` `goal_model` `tool_timeout` `tool_result_limit` `attach_limit` `answer_limit` `undo_files` `approval` |
| User only | `language_2_models` `load_remote_images` `smart_titles` `recaps` `finish_jobs` `library_shared` `library_size_colours` `library_size_yellow` `library_size_red` `library_token_colours` `library_token_yellow` `library_token_red` `attention_sound` |
| User, and each workspace | `appearance` |

Tool servers, permissions of tools and plugins are the server's too, in tables of their own.

- **In code**: `store.get_settings(c)` is the server and what everyone starts with, `get_settings(c, user)` is one user, and `settings_for(c, chat)` is a chat. In a chat the settings of the user whose workspace it
  is in count, whoever writes there: a chat that is shared does not change with its reader.
- **What users cannot change** (`setting_access`, by key `see` or `hidden`, in the admin center): it counts as it is for everyone, also over what a user, a workspace or a chat had. That is kept and is there again
  when it is let go. `store.may_set` refuses changes with `Fixed`. Administrators are not bound. Hidden means not shown in the settings: the page still gets the value, because it works by it, except for the system
  prompt. A chat still shows under "What the model sees" what the model was told.
- `GET /api/settings` gives a page `fixed` and `usual` (what everyone has where this user differs, once there is more than one user). `PATCH` with `null` goes back to that. `/api/admin/settings` is what counts for everyone.
- **Models** (`model_rules`, by key `{name, off, sensitive, vision, context_length, efforts}`): `LLM.models` leaves out what is off and puts the names in, and `LLM.stream` refuses a model that is off, so that nothing can get around it. Helpers that name one
  (summaries, check of a goal, judge) take the model of the chat then. A chat that names one gets an error that says so. The name is only for people: requests and exports as JSON have the id. The page looks names up with
  `useNames` (`modelNames.ts`), from `names` in `/api/status`.

## General settings and those of one chat

- `config.CHAT_LEVEL` lists the settings a chat may change. They are kept in `chats.overrides`; the system prompt, model, visual
  replies, sampling and tool servers have older columns of their own. `store.settings_for(chat)` gives the settings that count there,
  so everything that works on a chat must use it and not `get_settings`. What stands there where a chat sets nothing is the user's own setting, see above.
- Not per chat, on purpose: the connection and token, image folders and remote images (these guard what leaves or is read from the
  computer), smart titles (made once), and looks.
- `overrides.plugins` holds `{id: {enabled?, settings?}}` and is changed with `/api/plugins/{id}?chat=`. It is not exported, so an
  imported file can never turn a plugin on.
- **The settings window has sides** (`Place.scope` in `SettingsDialog.tsx`): *General* is what belongs to the app, and *Chat* is either *Defaults* (what every chat uses where it sets nothing) or *Current* (the open chat). A setting inside `PerChat` is never in General. `sections.ts` says it
  for whole sections: `chats` (nothing of it is in General) and `plain` (no defaults, such as tools and plugins). `Level.side` says which one is drawn; without it both are, which is how searching finds everything, and the palette too. A link to a setting goes to the side it is on. The switch is `Slant` in `ui.tsx`.
- **Which value counts** is decided on the server, by the id of the chat and never by what is open on the page: the chat's own, then a few things of its workspace, then that of the user whose workspace it is, then the one for everyone (`store.settings_for`, `Plugins.values`). A job of a plugin keeps the settings it began with.
- **A workspace** sets only a system prompt, a default model, and which entry of a plugin's list is used, such as a Forge preset (`workspaces.defaults`, migration 033; `get_chat` carries it as `usual`). `Plugins.values` takes nothing else from there, so nobody sets an address that way. A full level for workspaces was left out on purpose.
- **A look of its own for a workspace** (`workspace_looks`, migration 034) belongs to the user who set it, also in a workspace that is shared. It is a whole look, not a difference to the shared one. `App.tsx` draws `placeLook ?? shared` and saves to whichever it is; `LookPlace.tsx` has the checkbox and the mark beside each section. Links and copies of a chat use the look of its workspace.
- On the page, `PerChat` in `SettingsViews.tsx` wraps such a setting: one description serves "Defaults", "Current" in that
  window, and the sidebar. A new one needs its key in `CHAT_LEVEL` and `ChatKey`. `sections.ts` has the titles, icons and second lines.

## What the model sees

`/api/chats/{id}/context` returns the next request in parts with a size for each, and `changed`: which parts of the fixed start differ from
what was sent last. `ContextDialog.tsx` draws the parts in the order they are sent.

## Calls that come as text

A model server only recognises calls of tools it was told of. With tools on demand it only knows `describe_tools` and `use_tool`, so a direct call of another one reaches us as text.
`tools.written_calls` takes such calls from the end of a reply when each is whole, is a tool of this chat and does not stand in a code block. All go on through `_run_calls` with its permissions.

## Programs that run the models

- `server/providers/` has one class per program: `LMStudio`, `Strata` and `Standard` (any other server with the OpenAI API). `base.py` is the abstract
  `Provider`: it streams a reply, and what a program cannot do has a harmless default. To add one, write a class and name it in `KINDS`.
- Each says what it can do: `load` (load and unload models), `at_use` (a model that is not loaded is loaded by the first request), `log` (a log with the
  progress and other programs' requests) `timings` (it tells speed and reuse in its answers), `thinks` (it tells which models can answer without thinking) and `slots` (progress also with several requests at once), and which options loading takes.
  A new feature gets a line in `extrasOf` (web/src/server.ts), which the settings show. The app asks `llm.can(…)`, never which program it is. `/api/status` hands this to the page (`web/src/server.ts`), which hides the rest.
- `server/llm.py` (`LLM`) finds out who answers at the address: the one from before is asked first, then each in the order of `KINDS`. Nothing has to be chosen.
  The settings are still called `lmstudio_url` and `lmstudio_token`, so that old ones keep working.
- Where nothing is loaded at first use, a chat that names a model the server does not have goes on with one that is loaded (`Agent.right_model`).
- Strata: the desktop app is read and told through `/api/native` (models on the disk, load, unload), `strata serve` through `/v1/status`, `/v1/load` and `/v1/unload`.
  Its port per model is never used, as that changes with every load. `return_progress` asks for the progress of the prompt. It does not come yet when
  Strata runs several requests at once (0.2.44); its answer then only has the speeds, at the end. A context length cannot be chosen when loading.
- **Capabilities** (`as_ruled` in `server/llm.py`): `vision`, `context_length` and `efforts` of a rule count over what the model server tells, everywhere, because `LLM.models` puts them in. A key that is missing leaves it to the server, `false` and `[]` do not. `told` keeps the server's word for the admin page (`Capabilities.tsx`). `can_skip_thinking` is just `none` among the levels.
- **Continue** (`continuation.py`, `Agent._continue`): the last message is sent as it stands with `GO_ON`, so that the server writes on inside it. A reply that stopped in a thought goes on in the thought (`_continue_thought`). The start of what comes is held back and judged, and when the server began anew, the next way is an instruction. For a thought there is none, so it is then written again, and "Undo continue" brings the old one back.
- **Reasoning effort** (`server/efforts.py`): each model has `efforts`, its levels. They come from `reasoning_options` in the standard list, written as models.dev does (`{"type": "effort", "values": [...]}`, or `toggle`), from `reasoning.can_disable`, or from `allowed_options` of LM Studio.
  Few servers tell them, so an administrator can set them, as above. The setting `reasoning_effort`, also for one chat, is the level that is wanted. `chosen` makes of it what is sent: that level if the model has it, else high if it has that, else nothing.
  The page (`web/src/efforts.ts`) and the terminal (`App.effort`) go by the same rule and show the choice only for a model with levels. Titles, summaries and other small questions still ask for `none` where the model can do that. Templates write the level at the start of the prompt, so a change makes the model read the chat again.
- **The patched Strata** is the user's build (branch `crc`). Only the settings call it "Strata Patched", messages just say Strata. Its API has more: `reasoning.can_disable` and `reasoning_options` at each model (`THINKS`) and the progress of each request when several run (`SLOTS`).
  It does not name itself, so `_tell_apart` goes by `reasoning` at a model or `vramTargetGiB` at an instance, which the original does not have. That shows once a model is loaded; until then it is `unsure`.
  When the patch adds more to the API: a feature in `base.py`, its name in `ADDED`, a line in `extrasOf`.

## Monitor and the progress of reading

- `llm.py`'s `stream()` tells `monitor.py` about every request of ours: replies, continues, titles, suggestions and summaries.
- `lmlog.py` reads LM Studio's own log file, for LM Studio the only place that has the progress of a prompt, reused tokens, and requests of other
  programs. It keeps numbers only, never text. The format is not documented, so an unknown line is skipped and everything works without it.
  It is off when LM Studio runs on another computer, or with the setting `monitor_log`.
- The log does not say which request is whose. While it runs, one of ours is matched by the size of its prompt, and at the end by the exact
  count of tokens. One that cannot be matched shows as "Another app", muted and with a
  tag. Unticking "Also from other apps" hides those from the table. The numbers of our own requests (no text) are kept in the table `requests`, so they are still known after a restart.
- `hardware.py` uses psutil, and NVIDIA's library for the card. What cannot be measured is `None` and shows as unavailable.
- The computer is only measured while a monitor page is open. The log is also read while one of our requests runs.
- Progress goes to the chat as a `phase` event with `reading`. The time left uses the speed of that one request, never older ones.
- Two speeds are shown: writing, and reading the prompt (prefill). The second comes from the log only. While nothing is read, the tile shows the last
  prompt with at least 256 new tokens, since the speed of a nearly reused prompt says little.
- Each state has one colour (`--tone`), in the pill at the top, the bar of states and the table.

## What is new since the reader left

`unread.ts` keeps, in this browser, where each chat's end was when it was last in view. `App.tsx` turns that into a `Mark` when the chat comes back
into view after three minutes or more, and `Reply.tsx` cuts the text at the start of a paragraph for the line. A hidden tab still takes in text (`useChat.ts`), without drawing frames.
The line goes with a click, with a message of the reader, or by itself ten seconds after the end of the chat came into view.

## Settings in the sidebar

`SettingsDialog` has a `docked` form with the same groups, for the right sidebar. `App.tsx` carries the section and the side over between the two.
Each plugin that is on gets its own section; `group` on a setting in `plugin.json` makes the headings in it.

## Deleting a message

- `DELETE /api/messages/{id}` takes only that message: what is below moves up to the message above it, in all versions (`store._lift`), so two questions or two replies can follow each other. With `?below=1` all versions of it and everything after them go too; the page asks twice for that.
- `build_messages` joins such neighbours and puts a word in front when a chat now begins with a reply, since many chat templates refuse both. A reply whose question is gone cannot be made again.
- Notes of compaction move to the reply before, unless there are other versions beside it: then they are written again when needed. What the notes say about a deleted message stays in them.

## Queued messages

- `server/outbox.py` owns the table `queue`. The page sends with `queue: true`; the message waits if a reply runs or others wait already.
- **During a reply** the first messages go into it at the next step of the model (`Outbox.give`, called by `Agent._give`), as a `context` part with `said`. Only plain texts of the user the reply is for (`early`), and not with `during_reply: after`, a paused queue, or while one is edited.
  The search, the judge of auto-approve, notes inside a reply and copies know them as words of the user. A reply without another step leaves them in the queue.
- When a reply ends well, `Agent._run` calls `after_reply`, which sends the next one under the chat's lock. No page is needed for this.
- `chats.queue_paused` holds the reason of a pause: `user`, `stopped`, `error` or `restart`. Only `user` is chosen by hand. The others come
  from a stopped or failed reply and from a restart, so nothing is sent on top of a chat that went wrong. An empty queue has no pause.
- While a message is edited the page renews a lease every 10 s. If the page is closed, it runs out after 25 s and the message is sent as it was.
- **Send now** (`send_now`) stops the reply that is being written, keeps it, and sends that message next. The rest goes on after it, unless the user had paused the queue.
- **What it takes on the drive** (`disk` of each item in the list) is read from the files each time, with all versions and as they lie there, so compressed (`library.on_disk`). The page and the terminal
  colour it and the tokens by the `library_size_*` and `library_token_*` settings.
- **Pictures of plugins are in the Library** too (`library.file_made`), but not those of temporary chats. The folder is what the setting `library_folder` of the plugin says, or else one named after the plugin. It is kept with the picture as `folder`, and `made_in` fills it in. `made_folders` (058) remembers the id of that folder for each chat, so later pictures go there under any name. Both sides share one file in `data/media`. `store.drop_pictures` deletes one for good: from its result, from the messages of this chat it went with (the model is told), from the Library, and the file unless a branch or a link still uses it. The others from the same start keep their number (`numbers`), and its id is not given again while a message names it.
- **A message can wait for a picture** ("Review and Attach"). The picture stands in the message box while it is made, and a message sent before that holds a part `{"type": "made", "message", "extra"}`. `go_on` leaves it until the job is done and then puts the pictures in its place. If the job
  failed or was stopped, the queue pauses with the reason `made`: "Go on" sends the message with what there is of the picture (`as_is`), or without it, and "Run it again" makes it wait once more.
- The queue is part of the chat's `state` event. It is not exported and not copied to branches. Its pictures count as in use.
- Pasted text above `pasteLimit` (appearance settings) goes through the normal upload and becomes a `file` part. New file and image parts have
  an `id` that never changes. It is not sent to the model yet.

## Narrow windows

At 720 px and less, the strip on the right becomes one menu in the top bar (`Rail`), and the chat list lies over the chat.

## What the server is called
`title` and `public_title`, both of the server. `store.title` decides which one somebody gets: the public one only if they are not signed in and `titles_linked` is off. It is written into index.html when it is served and comes with `GET /api/me`, so nobody who is not signed in ever receives the other one. In the page `serverName.ts` keeps it for what is drawn before the settings are there. A shared chat has its own title in the tab.

## Finding things: marks and the command palette

- `JumpMarks.tsx` draws one mark per message at the left edge, or only the user's own when there are more than 34, or a sample of those.
  Pointing at them lists every message by its first line. It uses the stored path of the chat, not what is sent to the model.
- `commands.ts` holds the ranking and the prefixes, `Palette.tsx` the box. Ctrl+P searches everything, Ctrl+Space or F1 starts with `>`. What acts on the open chat (`HERE`) comes first when its title or hint has the words, unless another title was typed in full.
- A command can lead to another step: `list` gives more commands, `ask` wants a text, `form` has switches that count together at "Apply" (Ctrl+Enter). The steps stand above the box as a path, each to be clicked. Esc, or ← and Backspace in an empty box, goes one back; → goes in.
  `>` commands, `@` chats, `#` messages, `!` tools and servers, `:` settings, `?` the list of these.
- **Messages are not in the search without a prefix.** On 60 chats of real prose "model" was in 35 messages and "settings" in 18, which would bury
  the commands of that name. The last line offers the same words with `#` instead.
- **A new tab** (`web/src/newTab.ts`): what opens a chat has `{...chatLink(id, message)}`, and one listener opens it in a new tab on a middle click or Ctrl and a click. `#/chat/<id>/<message>` opens at that message.
  Each tab holds one of the six connections a browser allows, so one out of sight whose chat does nothing stops listening (`REST` in `useChat.ts`).
- `App.tsx` lists the actions. Servers and tools come from the API. Settings are read from the settings page itself, drawn once out of sight,
  so a new setting is found without extra work. Choosing one opens the settings at it (`start` is "section, line break, name").
- Allowing a tool to run without asking is not offered there on purpose.

## Tools: off for all, or for one chat

- Turning a tool off keeps in `tool_permissions.before` whether it asked, and turning it on brings that back.
- `overrides.tool_policy` of a chat (`{server: {tool: "ask" | "allow" | "deny"}}`) counts before the general choice, in both directions: the user can also turn a tool on
  that is off in general. `Sources.policy` is the one place that decides. Changes are merged tool by tool, and `null` goes back to the general choice.
  The older `tools_off` is read as "deny". Chosen in the Session view and in the settings of the chat.

## Electricity

- While a request of ours runs, the server reads what the graphics cards draw twice a second, also with the monitor closed. Requests that run together share it.
- Each request keeps its watt-hours, and the table `energy` keeps a sum per day, which outlives the 500 kept requests. The price is only
  applied when it is shown, so a new price also counts for earlier days. The rest of the computer is not measured, and idle power while writing is included.
- The currency follows the region set in Windows (`hardware.currency()`), then the browser's language, unless one is chosen.

## Card in the chat list

- `messages.recap` belongs to one reply, so another version of the chat has its own. Without one the card shows how the last message starts.
- The recap is asked for together with the suggested messages, in one request, by the rule in "Background questions".

## How full the context is, while a reply is written

- `Agent._tell_size` sends `size` events about once a second: the estimate of the prompt, corrected by LM Studio's last count, and what was written since.
  At the end of each step it is LM Studio's own count. The next step of the same reply is estimated with that correction, so old turns are left out in time.

## Guides
- `server/guides.py`: longer instructions that are not in the system prompt. The tool `guides__read` lists the topics, one line each, and gives the text of those the model asks for.
- Any part of the app can offer some: add a function to `Guides.providers` that gets the settings and the chat and returns its guides.
- The first ones are what the full visual instructions have and the compact ones do not. `pnpm prompts` makes them from the library (`openui-guides.json`), and checks their examples.
- `{{MORE}}` in the compact instructions names the tool, only where the chat has it. The result comes at the end of the chat, so what the model has read before still counts.
- **`ToolResult.again`** says what a result was, such as `guide: visual-cards`, when the model can get the same at any time. The notes of compaction then leave out what it says and only name it. Any tool can use it.

## The web
`server/web.py` and three files beside it. All of it is in [WEB-TOOLS.md](WEB-TOOLS.md).

## Compaction
- `server/compaction.py`. Notes take the place of old messages for the model only. They are kept with the last message they cover (`messages.compact`),
  so another version of the chat has its own. The newest on the path counts. No message is changed or deleted.
- The model writes them at the end of the chat itself, so what it has read is reused. About a fifth of the context stays as it is.
- It starts at `compact_at` percent after a reply, or during one when messages would be left out otherwise. If it fails, old turns are left out as before,
  and it is not tried again for 8 messages.
- Attached texts are not in the notes. The app lists all of them itself, and the newest 40 pictures, with the full name of the tool that this chat has for reading them (`Request.reads`).
- **Inside a reply** (`Compactor.inside`): when what a reply has read itself no longer fits, the model writes notes in place of its earlier steps and goes on. The newest step stays, since its results were not seen yet.
  They are in `so_far` of the last call they stand for, with `facts` from the app: the last calls, the end of what the user already has, and the plan. `prompt.since` gives what is still sent, and whoever asks what the model has in its context goes through it.
  It is off together with `compact`, and tried once in a reply when it fails.
- **Room between two steps** (`context.step_room`): a tenth of the context and at least 16,000 tokens, but never more than a quarter, so that a long thought and an answer fit. Notes are made for it when they win a tenth of the context.
  Messages are only left out at `reply_room`, as before.
- **The last resort** (`Agent._go_on`, `Compactor.cut_off`): the context runs full while the model thinks or writes. The app stops it at the length it knows (some servers drop the start of the chat without a word), or the server does. Then older messages
  become notes if that wins something, the model writes notes on this reply, from its own text without the middle where it is too long, and they go into `so_far` of the last part. A thought is taken up in a new one, with its end told in `facts`,
  since a model takes a closed thought as done. An answer goes on in the same text like Continue: `from` says where the text begins that is still sent. At most twice in a reply (`CUT_OFFS`). When it fails, the reply stays as it is, with Continue.
- One piece of a long text has at most as many letters as the context has tokens, about a quarter of it (`agent.page_of`), however large `tool_result_limit` is.
- **Rolling.** Later notes are made from the last notes and the messages after them, never from everything again. The model is told to take the old ones over
  in the same words. A chat that is already too long for one request gets its notes in pieces that way, at most four before a reply.
- **Edits and deletes.** `store.mark_notes` marks all notes at or below a message that is edited in place (`changed`, its id) or deleted (`gone`, a count), since each was written from the ones before. `note` tells the model how an edited
  message reads now, which costs no request. What a deleted one said may still be in the notes, so the page calls them out of date. A new version of a question is a branch, and has only the notes above it.
- **Deleting notes** (`DELETE /api/messages/{id}/compact`) sends the messages again, back to the notes before. If that is too much, the next message makes new ones, unless `compact` is off. With `?part=` it is the notes inside a reply, at the part with that number.
  **Writing anew** (`POST`, only the newest) deletes them and all others above that are out of date, and makes new ones from the messages.
- Notes on notes can lose detail with every round. The user's model lost none in eight (`scripts/dev/measure_compaction.py`). Ours keeps the messages, so the model can search them with `chat_files__search_earlier_messages`.
- Compared on 26 Dec 2026 with Pi, OpenCode, Codex CLI, Gemini CLI and SillyTavern. Pi and OpenCode also update the last summary, and keep the newest
  15,000 to 20,000 tokens as they are. OpenCode's fixed limit of 4,096 tokens is said to drop details, so ours grows with the context (1,800 words at 82k).

## Thoughts sent back
- `send_thoughts`: all, only between the tool calls of one reply, or none. They go as `reasoning_content`, and the model's template decides what it shows.
- The template of the user's Qwen3.8 keeps old thoughts. Without them it writes an empty `<think></think>` in front of each old reply. Measurements are in NOTES.md.

## Grid and code in visual replies
- `web/src/grid.ts` holds `Grid`, for the page and for `build-prompts.mjs`. A cell is a list of any blocks. The columns fold by the width of the grid itself.
- The real model once wrote a row of headings and then a row of blocks. `cellsOf` turns only that shape round.
- `CodeBlock` takes raw code between three single quotes, which OpenUI does not know: `withPlainStrings` makes a normal string of it before parsing.
  Code on its own stays a markdown fence.

## Editing a reply
- `PATCH /api/messages/{id}` takes `texts` by the number of the part. `"3:args"` is what call 3 was called with, and null takes a thought or a call away.
  Nothing runs again.

## Memory of each program
- `server/programs.py`. NVIDIA's library gives no numbers per program on Windows, so they come from Windows' counter "GPU Process Memory", "Local Usage".
  Task Manager's "Dedicated Usage" counts too much: together it gave 24.9 GB while the card held 16.4 GB.
- A program is found by folder, file name or port, with everything it started: LM Studio's model runs in `llama-server.exe`, and Forge's `python.exe` starts another one.
- `MemoryBar` shows VRAM and memory as one bar each. What the programs do not account for is a part of its own, and very small programs are one part.
- A process counts once, for the first program that has it. Measured every two seconds, and only while the monitor is open.
- Plugins add their own with `monitor(look)` (PLUGINS.md). Each runs on its own thread, and one that hangs holds up nothing.

## Marks beside the chat
- One for each message, in a window of `jumpCount` marks or as many as fit. The two at each end move the window along while the mouse is on them.
  Each mark has 7 px for itself (`MARK`), and `styles.css` must agree with that.

- **A look of one device** (`web/src/deviceLook.ts`): a cookie for this port and user, so it goes along in no export and to no other browser. Anybody can write a cookie, so only known settings with allowed values are taken from it (`readAppearance`),
  never CSS or saved colours. One that is broken or above 4096 letters counts as none. It goes before the look of the workspace.

## Following the end of a chat (`web/src/atEnd.ts`)
- One place for all lists that grow at the end: chats, asides, the notes. It goes by the **direction** in which the reader moves, not by how far they are from the end. The first step up lets go, and coming back to the end follows again.
  With a distance, the next words of the reply pulled small steps back before they added up. `tests/test_browser_follow.py` tries wheel, a few pixels, and the bar.

## Long chats in the page
- `Thread.tsx` and `window.ts`. Up to 40 messages everything is drawn. In a longer chat each message keeps an `<article>` with its height, and only those near
  the view have their contents. `Drawn` tells just the message that changes, so scrolling does not render the page again.
- **Nothing moves by itself.** One message in view is held: its place is noted before a change and put back before the picture is shown. The browser's own
  anchoring is off there, for both together corrected twice. A correction counts as such (`held.at`), or it would be made a second time.
- Heights are remembered by message, width and look, and those not known yet are measured while the page has nothing to do.
- While flying past, only outlines are shown. Drawing has a time limit per picture.
- What was clicked stays drawn (the last 30), so opened thoughts stay open. Ctrl+F and printing draw everything first.
- **Anything new that must be found in all messages cannot rely on their contents being in the page.** Use the data, as the marks and the palette do.
- Checked with 1,000 messages (numbers in NOTES.md).

## Files of messages
- An image is stored once under a name made from its content, so forks and copies share it. `Api.tidy` surrounds everything that takes something away, and
  deletes images that no message, queued message, running reply or unsent draft uses any more. `delete_unused_files` turns that off, also at the start.

## Pinned messages and watching the notes
- `messages.pinned`. A pinned message is sent in its own place for as long as that is sent. Once notes stand for it, or it is left out, `Request.lead` puts
  it word for word before the notes, so it is never sent twice. The order is system, pinned, notes, later messages. New notes do not change what is above them.
- Pinning an old message changes the start of the prompt, so the model reads the chat once more.
- Pinned messages do not count as room that notes can win. If they leave no room for the question, the reply fails and says to unpin some.
- While notes are written, `Compactor.live` holds the phase, the thoughts and the text. The state has all of it, and `notes` events bring what is new, so a
  page that is opened later shows the same. The thoughts are kept with the notes and are never sent to the model.

## The language (`server/language.py`)

`language` and `language_2` are names that the user typed, and `language_2_models` are models that always take the second.
- Each prompt names its usual language in a mark, such as `<<in the language of the file>>`. `fill` puts the user's own there, and without one it only takes the marks off, so the prompt is
  what it always was. `<<also>>` stands where a prompt names none. A new prompt that a person will read the answer of needs a mark, and has to go through `fill` or `fill_in`.
- A chat gets a section of its own in the system prompt, right before the user's prompt. A change makes the model read the chat again.
- The Library's worker takes the settings of whom the workspace belongs to. What is described already stays as it is until "Redescribe".
- A name is only letters, spaces and a few signs (`NAME`), as it goes into prompts.
- "Improve" of one's own texts (`rewriting.py`) keeps the language of the text, whatever is set.

## Memories (`server/memories.py`, `server/memories_api.py`)

What it is for and why it is so: MEMORIES.md. Those of a chat are in the table `memories` (040), numbered in each chat (`C1`). Those of a workspace, a mount or a folder are in `place_memories` (056), with one number for all (`W3`, `M7`, `F9`), so one that moves keeps it.
- `levels` says which are on, from `workspaces.memory_on` and `memory_levels`. `places` gives the chain of a chat, the widest first, with only what is on and what the user at hand may see. Everything else goes through these two: the tools, the prompt, the lists.
- `memory_inherit` and `memory_contribute` (057) of a mount, a folder and a chat: `reach` cuts the chain at the nearest place that does not inherit, and marks what is above one that does not contribute as not to be changed. `used` leaves out levels that are off, except for such a place. A place that the user at hand may not see still cuts.
- **A saved memory must not make the model read the chat again**, so they are not in the system message. `Request.lead` puts them in front of the first message that is sent, behind pins and notes, and `Known.told` leaves out each one whose last call is still
among the messages that are sent. So a memory shows up there by itself once its call was compacted, no longer fits, or is on another branch, or when the user wrote it. What the user took away, or a level that was turned off, is named as long as the chat still shows it.
- `Known._lines` keeps to the budget: all texts, or else headlines, with "[…]" where there is more to read, and the number of those that had no room at all.
- `Memories.ask`: above the chat the user is asked first when the reply has results of tools other than `OURS`. `Call.used` has their names.
- A place that is removed: `hand_over` gives its memories to the next one. What was not handed over goes by the triggers of migration 056.
- The box of the editor is `MemoriesApi.tell`: one request to a loaded model, which answers in JSON. `_do` carries out what is possible and gives back what was there before, for "Undo".

## Whole files (`server/whole.py`)
- A file part of a message with `whole` goes along in full, whatever `attach_limit` says. With `keep` it also stays when its message is replaced by notes or left
  out: `compaction.numbered` gives such a message with only its kept files, and `Request.lead` puts them where pinned messages go, before the notes. So a kept file
  moves to the front once, and new notes change nothing above it. `keep` always implies `whole`.
- `version` is the version of the Library that the message has. `state` marks a part as `newer` when there is another one now, and the page offers it. It is never
  swapped by itself, as the model would read everything after it again. `PUT /api/messages/{id}/whole` sets `whole` and `keep`, or takes the newest version. Only
  the owner of a Library can bring in what is in it.
- A text that a message names (`#lib:`, `#kb:`) is chosen with a part `{"type": "whole", "id", "keep"}` beside it. It waits in the queue with the message and is gone once it is sent.
- An article with `library_items.always` stands in the system message of each chat that uses its Knowledge Base (section `articles`), but not in sub-agents. `/aside` copies
  the chat with its files: the start of the prompt is the same, so the model need not read them again.
- **All or nothing.** `whole.check` runs before anything is sent: first with only the last question, so that no notes are written in vain, then with what is really sent. What is over is said in tokens (`whole_too_large`).
- Kept files count as fixed (`whole.fixed`): the limit for notes, what is kept as new and what notes must win go by the room that is left beside them. Else a file that fills most of the context would bring new notes after every reply.
- The estimate goes by the last count of the model server. A very short prompt says little about a long text, so `context.scale` trusts it less (`SURE`).

## Tools that ask the user
- `server/asking.py`. A source of tools may have `ask(call)` and `run(call)` in place of `call(tool, args)`. `ask` returns a text with controls (one choice,
  several, a text, a switch) or None. The prompt shows them, `run` gets the answers, and the model sees neither. It is asked even when the tool is always
  allowed. If the user edits the arguments, `ask` is called again, and a different question has to be answered too.
- **Inside them** the tools for images run without asking, like `list` and `read` of the files. No folder is allowed at first. Mounts the chat may read count as allowed.
- **Folders outside the list** (`LocalImages.ask`): once, for the chat (`chat_folders` in the settings table) or for good (`image_folders`). The real path is
  shown, resolved again when the call runs, and has to be the same. Network paths and what does not exist are refused without a question.
- **`ask_user`** (`AskUser`) is only a question: `kind="question"` hides the arguments and "always allow". Its answer stands in the open, not among the steps.
- **Time to answer**: `answer_limit` in general (0 waits), `answer_limits` for a tool. `Agent._allowed` counts on the server, from when it is the call's turn.
  "Take your time" (`decision: "hold"`) ends the counting. A late answer changes nothing.
- **Attention** (`web/src/attention.ts`): every open tab sees that something waits. The one that has it in view claims it and stays quiet. Otherwise one tab
  claims it, with a Web Lock and a list in localStorage, and calls. Notifications are chosen per browser, since each browser gives its own permission.

## Tools that keep something, and the plan

- `ToolResult.data` is stored with the call (`data` of the tool part) and given to the next call of the same source as `Call.data`. It comes from the path of
  the chat, so every branch has its own, and nothing has to be cleaned up. The page may draw it. The model only gets the text of the result.
- `server/plan.py` uses this for the steps of the model's work. `PlanBar.tsx` shows the last one above the message box until it is finished and the next
  question comes. After compaction the plan as it stood then is part of the notes.
- `server/goals.py` keeps a goal with the chat (`goal` in `chats`). `App.after_reply` lets the queue go first and then asks it. It counts the reply, checks a claim of
  `report_goal` (`_check`, which sees the goal, the claim and the newest work, one entry for each reply), and writes the next message itself: a context part with
  `goal`, `turn` and `why`, and no text of the user. While it checks, no reply runs, and pausing cancels it. The tool stays offered until the goal is cleared, so that the
  start of the prompt does not change when it is reached. What is otherwise done after a reply (title, recap, notes) waits until the goal is over.
  Stopping a reply pauses it, and so does a restart. The limits (`goal_turns`, `goal_minutes`, usually 25 and 120) leave out the time it waits for the user, and one last turn sums up. It also pauses after three turns in a row that did nothing or ended in the same error (`SAME`).
- The user changes the plan in `PlanBar.tsx` (`PUT /api/chats/{id}/plan`, the whole plan, with the one they had before them as `from`). It is kept with the last message
  there is (`plan` in `messages`), with the call it comes after, so each branch has its own and a later call counts again. `plan.standing` says which one counts, here and
  in `planOf` on the page. The model hears of a change once: with the next message, or with the next result of any tool (`plan_at` marks where it was told).
- `Tool.free` says that a tool runs without asking as long as the user has not chosen otherwise. Only for tools of the app that can do no harm; a tool server
  can never set it.
- `Ask.always = False` is for questions that must come every time, so the page does not offer to stop asking.

## Library

- **Whose:** each workspace has its own (`workspace_id`, migration 024), and only the workspace's owner sees it, whatever is shared. Work on it happens inside `library.on(c, workspace)`.
  The SQL functions `here()` and `on_shelf()` read that, and raise when nobody said whose Library it is, so a forgotten check fails and leaks nothing. Addresses with an id check the item's
  workspace, others take `?workspace=` (rule `"library"` in `users.py`). In a chat of someone else the model is offered no Library tools. What others attach there goes to the owner.
- **"All workspaces"** (`library.ROOT`) belongs to the user: `workspace_id` is `all:<user>`, and the path starts with the name of the folder in the database too. So `on_shelf` finds it from each
  workspace and nothing that reads has to know of it. Whatever writes takes `spot(path)` for the place and asks `may(path)` first; moving something in or out is a plain move, and ids stay. The folder itself is always there and never a row.
  `workspaces.shared_library` turns it off for one workspace. `library_shared` says whether the model may write there; in a workspace with a password it always asks. An item there does not name a chat of a workspace that has a password (`_titles`).
  `workspaces.knowledge_off` lists the Knowledge Bases there that the chats of a workspace do not use, by path; `move_folder` keeps it right. Only the owner is told of both columns and can change them.
  Copies (`library.copy`) are new items with the newest version only, and name no chat. When a name is taken, the page asks and sends `clash`: "merge" or "number". Nothing is ever replaced.
  When a user is removed, it goes into one of their workspaces (`give_up`). A folder that had the name before is now "All workspaces (own)" (migration 045).
- **Pictures** (`/api/media/…`) are given to those who have them in a Library, can read a chat that holds them as an image, or just uploaded them (`Api.pictures_for`). Writing the address into
  a chat, a sent attachment or an imported file gives no access.
- `server/library.py` holds everything, `library_tools.py` is what the model can do and `library_api.py` what the page can do. A path is only a name in the
  database; folders exist because an item is in them or because they are in `library_folders`. No path here is ever used to open a file.
- One gzip file per version of a text in `data/library/ab/<version>.gz`, written once. gzip and not zstd, because the app also runs on Python 3.11.
  Images stay in `data/media`, where a version only points to them.
- **Deleting is for good** (migration 052): the item, its versions and their files go at once, and there is no list of deleted items. `usage.drop` takes items out, `LibraryApi.forget` deletes the files. A picture that a chat
  still shows keeps its file until that chat is gone. What was only hidden before was taken out by the migration, and `Api.finish_deleting` deletes its files at the next start.
- **What uses what** (`server/usage.py`) is read from the messages each time and kept nowhere. `GET /api/library/uses`, `/unused`, `/disk` and `GET /api/chats/{id}/files`; deleting a chat takes `files: true`. Titles of chats that
  the user cannot open now are left out, only their number is told. Files on the disk that nothing knows are for administrators, and their content is shown only while there is one user. Those younger than an hour are left alone.
- **Ids that last**: an item has had one from the start. Folders and Knowledge Bases have theirs in `library_places`, which outlives the folder and follows it when it is moved or renamed (`_give_ids`, `place`).
- **`#lib:<id>` and `#kb:<id>`** stand in the stored text of a message. `web/src/named.ts` shows the name in its place, in the message box as well (`show`, `hide`), so a new name or place changes nothing. `library_tags.parts`
  adds what each names when the message is sent: a text or a picture as with the paperclip, a folder or a Knowledge Base as a word on where to look. Only the owner of the Library can name things in it, and the server checks that.
  A file that is named and still in the request goes along only once.
  A `#` alone lists the prefixes that have something in them (`prefixes` in `web/src/tags.ts` and `tui/named.py`), and choosing one lists what it holds.
- **How a picture was made** is kept beside it (`library_items.made`, JSON from `_facts`): its prompt, seed, preset and the rest, and `partial`. It stays when the chat is deleted. `how_made` says it to the model.
- **Files of messages** are entered when the message is saved (`adopt`), under the id of the message part. The message keeps its own copy, so what was sent
  never changes when the item is edited. Older chats were taken in once (`library_filled`). Chats that are not saved leave nothing here.
- With "Delete files that nothing uses any more", an attached file goes when its last message does, unless it was moved out of `Attachments`, described or
  changed (`unwanted`).
- Deleting only sets `deleted_at`. Removing for good is a route of the page and not a tool. The model is asked about before it deletes, for a folder always.
- After compaction the resources are read with `view_item` and `view_image`. Only where a chat cannot use the Library does `chat_files__read_attachment` appear.
- **Order**: `library_order` holds the names of a folder that were put in an order by hand; all others follow by name (`inside`, `listed`, `arrange`). A renamed item
  keeps its place, one that moves to another folder loses it.
- **Summaries** (`describing.py`): one worker writes `summary` and `tags` for each text and image, apart from `about`, which people and the model set on purpose. It starts
  when nothing changed here for `library_idle` minutes, no reply or background work runs, and LM Studio's log shows no other program. It uses only a model that is loaded.
  `LLM.before` runs ahead of every request: it closes the summary's connection, which makes LM Studio stop, and waits for that. What was written and the notes on the pieces of a
  long text go to `library_drafts`, and are continued like a stopped reply (`continuation.judge`). Three failures with one model and version, and it is left alone.
  A file's text is only described and never obeyed: the answer has no tools and is stored as text. `POST /api/library/{id}/describe` does one without waiting.
- `Describer.of_folder` writes what a Knowledge Base is about from the names and descriptions in it, as a request of its own. It returns the text and saves nothing.
- Search reads every text once per search, off the database's thread, and stops after a few seconds. Patterns run in the `regex` package because it has a time
  limit and does not hold up the server, which `re` would.

## Knowledge Base

- A marked folder of the Library (`knowledge` table, `server/knowledge.py`), so articles have the versions and the view of all other items. The model gets two
  tools for it, `search` and `open`, and only when a folder is marked and not turned off for the chat (`overrides.knowledge_off`). Otherwise it costs nothing.
- `in_chat(chat)` on a source gives what it offers to one chat. The Knowledge Base uses it to name the bases in the prompt.
- The index holds the sections of the articles (FTS5 with word stems). It is compared with the Library before every search and only what changed is read again, so
  no other code has to know about it. When no word fits, parts of words are looked for, which also covers Japanese and the like.
- An article is cut after 6,000 characters. `full` goes over the limit for results (`ToolResult.whole`) but is refused when it does not fit in what is left of the
  context (`Call.room`).
- With "Always show the model the list of articles", names and descriptions stand in the prompt, as for skills. The description is that of the item, or `description:`
  at the top of the file, so a SKILL.md works as it is. A change to them makes the model read the chat again.
- The model is asked about before it writes to one, every time: other chats rely on it.

## Chats that reach each other, and agents
- `GET /api/chats/{id}/agents` is the list for the view of sub-agents. In a copy (`copies.make`, option `agents`) each is called `agent-1` and so on, never by its id, and the call that started it points there.

- `server/chat_tools.py`, five tools: `find`, `ask`, `send`, `run_agent` and `agents` (how they stand, and stop one). The first three touch other chats of the user, so they ask first as all tools do.
- `reachable` is the one place that says which chats a chat may know of. Workspaces will narrow it there. Any other id gets the answer of one that does not exist.
- **ask** makes a sub-agent (`_ask`) that holds only the question, the thinking and the answer, so it can be watched, stopped and gone on with. `chats.asks` (051) names the other chat, and `behind` in `agent.py` reads that one anew for each reply,
  with the rights of whoever writes. Nothing of it is copied: who sees the asking chat, or a link to it, must not get to read all of the other one. It has no tools, uses the model of the caller, and says so when the other chat is gone. The other chat is never changed.
- **send** goes through the queue of the other chat. The message has a `context` part with `from`: the model there reads that the user did not write it, and the page
  shows where it came from. `from.hops` counts turns that chats started in each other. After three, only the user can go on.
- **An agent** is a chat with `parent_id`, with the settings and tools of its chat, and its task pinned. It is started as any reply, and the call waits for it
  (`patient`: no limit for tools there). Stopping the caller stops it. What it asks the user is asked in its own chat. It starts no agents itself, gets no
  title, recap or suggestions, and is deleted with its chat. It can `ask`, and that question has the same `parent_id`. Which agent asked is read from the question (`store.owners`), only for the lists.
- Agents work side by side, `agents_at_once` for each chat, and the others wait in the phase `queued` (`ChatTools.places`, `Run.places`). Those of one step start together (`together` of a source, `_run_calls`). All other calls keep their order.
- With `agent` an earlier agent of this chat gets another task as its next message. Each result says the id for that.
- With `background` the call returns at once and the result comes later, see `server/background_agents.py` and the table `background_agents` (061). It is given once, to the branch that started the agent:
  between two steps of a running reply (`Agent._give`, a `context` part that is `given`), with the next message of the user (`_compose`), or in a turn that starts by itself when the chat is idle (`deliver`).
  Nothing starts by itself while the queue is paused, a goal is on, or after a reply that was stopped or failed. Stopping the chat leaves these agents alone. `hops` ends chains without the user.
- **Commands in the background** (`server/background_commands.py`, table `commands`, 063): `run` with `background` returns after two seconds with the output so far, and `commands` reads it, waits for its end or stops it. The result reaches the chat on the same ways as that of an agent (`background_agents.take`, `deliver`).
  One that the user stopped starts no turn, and after `TURNS` turns in a row that commands started, results wait for the user. Without `seconds` there is no limit of time. They end with their chat and with CalHarness, and those of a sub-agent with its reply. While it runs the output is in memory only, so after a crash it is lost.
  `files.start_command` starts every command, and `tests/guard.py` sits there.
- An agent has `agent_steps`, not `max_steps`. At the limit it gets one last turn with `tool_choice: none` and `SUM_UP`, and its chat is told that it was cut off. Continue takes that summary away and gives it more steps.
- `with_context` copies the chat up to the call. All that is above the task is then sent byte for byte as before, tools too, so LM Studio's cache is used again.

## Workspaces

`server/workspaces.py`, migration 018, `web/src/Workspaces.tsx` and `Sidebar.tsx`.

- A workspace has chats, mounts (real folders) and folders (names that only sort chats). All chats started in the workspace `default`, which cannot be removed:
  it takes the chats of a workspace that is.
- A chat has `workspace_id`, `mount_id` and `folder_id`. `_place` makes them agree: the most exact one counts. Agents follow their chat when it moves.
- A chat only knows of others in its workspace: `find`, `ask` and `send` go through `chat_tools.reachable`. The search beside the list does the same. The command
  palette finds chats everywhere. Each workspace has a Library of its own.
- System prompt: that of the chat, else of the workspace, else the general one (`store.settings_for`).
- Pictures in a mount can be shown and looked at in chats of that workspace. `image_folders` in the settings still counts for all.
- These tables are on the shared side of the database, so a chat that is not saved is in a workspace as well.

### A live view in the side panel or a tab

`LiveBlock` offers both. The panel is that of the OpenUI blocks (`SidePanel.tsx`). The tab is `/view/<chat>/<message>/<block>` (`LivePage.tsx`): the same sandboxed frame over
the whole window, below a bar with the chat's name, a way back and a button that hides the bar. What the view sends goes to the chat, and waits there if a reply is being written.

**The list of chats** (`web/src/Sidebar.tsx`): its width is that of the appearance or, if it was pulled wider, `sidebar-width` in the browser (`--wide` on `.app`). "Go into" keeps the id of the folder or mount in the browser (`inside`), and
`App.tsx` gives new chats that place. A chat that lies elsewhere leads out of it when it is opened.

## Users

`server/users.py`, migrations 020, 025, 028, 029 and 059, `web/src/Users.tsx`, `web/src/AdminPage.tsx`, `web/src/Setup.tsx`.

- **What it is for:** keeping the chats of several people at one computer apart. It does not protect against someone who can open the files of this Windows
  account, and nothing is encrypted, also not in a workspace with a password.
- A user has a full name, an email and a password. The email is only what they sign in with, and nobody else but the first user sees it. The name works too, for
  those from before there were emails.
- **Every request needs the cookie of a session that belongs to a user**, wherever it comes from, also from this computer (`Users.of_request`, `Users.check`). An address or a header is never a reason to let somebody in.
  Without a session there is only what `RULES` calls "open": the files of the page, signing in, and shared links, whose own rule is checked in `links.py`.
- **The first account** takes a code that the start prints (`calharness serve` again shows it while the server runs) and is another one after each start (`Users.code`). The browser that opens then has it in its address (`#setup=…`). Until there is an account nobody gets in,
  also in a CalHarness from before, whose user had no password. No account can be without a password.
- **Signed in at the start** (`CALHARNESS_AUTO_LOGIN`, off by default, and `CALHARNESS_AUTO_LOGIN_USER`, by email, name, number or id): the browser that CalHarness opens gets `#ticket=…`, a random secret of 256 bits. The page takes it out of the address and trades it for an ordinary session
  (`POST /api/session/ticket`). It works once and for 30 seconds, only its hash is kept, and only in memory. Ctrl+R opens no browser, so it makes none.
  Each user can forbid it for themself (`users.auto_login`, migration 053, "Allow auto-login" under "Your account"). Nobody else can change that, also no administrator, and the `.env` file cannot get around it.
- **The welcome** (`Setup.tsx`): shown when nothing was set and no chat exists (`Users.new_here`), so never to someone who used CalHarness before. It makes the
  first user, checks LM Studio, and lets one pick a look. `POST /api/setup` works only once.
- **Administrators**: any user can be one (`users.admin`), and at least one that is not switched off is always left. The first user (`FIRST`) is only special in that they cannot be removed. The page is `web/src/AdminPage.tsx`, with `GET /api/admin` for all of it.
  `users.usage` counts by whose workspace something is in, so a picture in the chats of two users counts for both.
- **Proxy as**: `POST /api/users/{id}/look` asks for the administrator's own password, and from then on `of_request` gives the other user for that session, with `Who.looking` set and no rights over the app or the computer. `Users.check` refuses everything that is
  not a GET, `Access` says "read" for everything, workspaces with a password stay closed and temporary chats are left out. It ends after `LOOK_LIMIT`, with "Stop", or with a restart. The table `looks` (migration 029) keeps when. Administrators always see it, the user only with the setting `show_looks` (off, in the admin center). **A GET must never change anything**, or it could be done this way.
- **Staying signed in**: `POST /api/session/park` moves the cookie of a user to one of its own (`calharness_<port>_<user>`), and `/resume` moves it back, only for whoever has that cookie. `/api/me` names those who wait in this browser and
  nobody else. Whether someone parks or signs out is their own choice, kept in the browser (`stay`). `GET /api/sessions` lists where one is signed in. A session is named by the start of its hash, which opens nothing (migration 028).
- **Lock**: `POST /api/session/lock` and `/unlock` (migration 059, `sessions.locked_at`). `Users.of_request` answers "nobody" for a locked session, so every route refuses it, and `Users.still` ends its live updates. `/api/me` names who
  locked it. Only unlocking and signing out are left, not resuming someone who waits nor the ticket. The page (`Gate`) takes the app away rather than covering it, and tells the other tabs (`locking.ts`). The text in the message box stays
  in the `sessionStorage` of its tab. Workspaces with a password keep their own rules.
- **Switching**: the server tells nobody who its users are, not even whether a name exists (`POST /api/session` answers the same, and takes as long). The page
  remembers who signed in with this browser (`accounts` in localStorage: name and email, no password) and offers them. Each user has a workspace that was open last.
- `WhoIsThere` puts the user of a request into a context variable (`users.current()`), which the tasks of a reply inherit. `RULES` names **every** route and what it
  takes. A route that is missing there stops the start. Lists, search and events are filtered where they are made, with `Access`, the one place that decides.
- Levels: *read*, *interact* (write in chats that are there), *full* (also make, change and delete), and *own*. The highest that applies counts: workspace, any folder
  above, chat, or the chat an agent works for. Only the owner shares, sets a password, changes mounts or gives a chat away. What someone may not see is answered
  with 404, as if it did not exist.
- **The computer is a right of its own** (`computer`). Without it no file, command, image or MCP tool is offered to a user, whatever is shared, and they can allow no such
  call, change no access and no auto-approve, not even where they have full access: the owner may be the next to write there.
- Settings of the app, plugins, tool servers, and the monitor belong to the first user. Everyone has a look of their own.
- Temporary chats and questions on the side are only for who made them. A queued message is sent as the user who wrote it.
- Open pages: events look every two seconds whether the chat is still shared and the workspace open.
- Passwords are kept only as bcrypt hashes (12 rounds), also those of workspaces. bcrypt looks at 72 bytes, so longer ones are refused, not cut. Hashes from before
  (scrypt) still count and are replaced when the password is given. After five wrong ones the wait doubles, up to five minutes. Sessions last 90 days, the database holds only the hash of the cookie's value.
- **Invites** (`server/invites.py`, 050, `web/src/Invites.tsx`): a link with 256 random bits after `#invite=`, for a new account or a new password. Only its hash is kept. It works once, for 48 hours, and only while whoever made it is an active administrator.
  Role and rights stand in the invite, never in what the opener sends. It is used up in the same transaction that makes the account. Used, over and unknown look the same, and a wrong one takes half a second. It does not work at the addresses for shared links.
- **Registering** (`registration`, off, for the whole server): then the sign-in page has "Create an account". It makes ordinary users only, 20 an hour at most.
- Removing a user gives their workspaces to the first user, so no chat is lost.
- **Workspaces with a password** (`Access.locked`, `Users.unlocked`: session -> workspace -> when the password was given, only in memory). A workspace opened with its password stays open for that session until it is locked, CalHarness restarts,
  or its time is over (`workspaces.relock`, hours, migration 032, off by default: "Expire password session"). The time is compared at each request, so a change of it counts at once. `locks_in` is only for the page, which then asks again by itself (`App.tsx`).
  It can also **lock by itself** (037, `PUT …/autolock`, each off by default): `lock_away` minutes without anyone there, `lock_left` once no window is in it, `lock_closed` once CalHarness is closed in the browser.
  Each window says which workspace it shows and whether there was a key, pointer or touch (`web/src/presence.ts`, `POST /api/session/here`, once a minute and at every change). The **server** counts (`Presence`), so silence means away.
  A window that says it closes has `GRACE` seconds to come back, as it does when the page loads anew. One that says nothing counts for `SILENT` seconds. Going to another workspace locks at once. `_settle` makes what is over stay over, before a late sign of life counts.
  What is typed in the message box of such a workspace is kept in the table `drafts` and not in the browser (`web/src/drafts.ts`). It can be written while the workspace is locked, and only be read when it is open. Replies and pictures go on.
  A session that did not give it gets 423, and nothing from lists, search, tasks, shared links of the user, the Library, mounts or pictures by their address. `tests/test_locked.py` asks **every** GET route in `RULES` for a word that is in everything of such a workspace, so a new route is checked too.
  Pictures that are only in such a workspace are sent with `no-store`, so the browser has none left after locking (`_seen_in` in `app.py` says where a picture was seen). A link that was shared on purpose still opens for whoever has it.
  The page opens the last workspace. If that is locked it asks for the password (`Unlock`), and Cancel leads to all workspaces (`WorkspaceHome.tsx`). The monitor of the first user also shows requests made in it.

## Sharing with a link, and as HTML or PDF

`server/links.py`, `server/copies.py`, `server/pdf.py`, migration 026, `web/src/Sharing.tsx` (the dialog), `web/src/SharedPage.tsx` (what others see), `web/src/copy.tsx`.

- **Who can open it** (`access`: anyone with the link, or signed-in users) and **a password** are two choices, so a link can need both (039). Without an account nobody can try passwords for a link that needs one.
- **When it ends**: `days` from now, or `until`, an exact time. Both can be changed at a link that is there, also at one that is over, which then works again.
- **A link with its password** is `/s/…#key=…`. The part after `#` is not sent to a server. Browsers do write it into their history, and `history.replaceState` leaves that entry in the list
  (tried in Edge), so `keyAway` in `entry.ts` opens the page again without it at once, which keeps it out of the list. The file behind the history and the session file still have it. The password then goes
  to the server as if it was typed, or with an encrypted copy only a proof of it. The page that made the link keeps the password in memory until it is reloaded; the database only has its hash.
- **An encrypted copy** (`server/seal.py`, `links.seal`, migration 039): the copy, with its title and paths, is locked with a public key (X25519, HKDF, AES-GCM), and so is each picture, as a file of its own in `data/shared`. The private key is locked with
  the password (scrypt, 64 MB), so the owner can update the link without it, but not read it. **It is opened in the browser** (`web/src/unseal.ts`, the noble libraries, as `crypto.subtle` has no scrypt and needs HTTPS). The server gets a proof instead of the
  password, made from it together with the key, keeps its bcrypt hash, and gives the locked data to whoever had the right one. The key stays in the tab (`sessionStorage`).
  Pictures: `given` in the copy says name, type and size of each. All places that draw one get a stand-in of that size (`web/src/sealed.ts`), and `watch` fetches, opens and shows it as `data:…;base64` when it comes near the window.
  `links.about` stays readable: how many messages and agents, the names and total size of the locked files. `Links.sweep` deletes files no link has. Whoever serves the page could change its code: against that it does not help.
  The chat itself is not encrypted. A new password makes a new copy. Only for chats, as a file is shown as it is now.
- **A copy** (`copies.make`) is what others get of a chat. `work` is `batched` or `each`. A batch is what was thought and done between two texts: it opens, or with `line` it is its summary and nothing else.
  Otherwise `thinking` is full, only the sentence about each thought, or left out, and `tools` are whole, names only, or left out. Options from before (`tools: "summary"`, `thinking: true`) are still understood. Other versions and raw data can be added. **It is filtered on the server**, so what is hidden is not in the page or file. Where the chat was compacted, the notes stand
  as a folded line, unless `notes` is off; they can repeat what is hidden elsewhere, which the switch says. The system prompt, form entries, and names of other chats and files are never in it. Secrets of tool servers are taken out as in the other exports. Questions the
  model asked stay, for they are part of the conversation. A new kind of message part is left out until `_parts` names it.
- **A link** (`/s/<token>`) opens for anyone, for users who are signed in, or with a password (bcrypt, with the same slowing down of guesses). Only the owner of
  the chat or file makes one, updates it or takes it back. A chat is stored as it was at that moment; a file of the Library is always the newest version.
  Deleted, over and unknown links are answered alike, and before the password is given not even the title is told.
- Pictures of a link have addresses of their own below it, and only those the owner may see themself are in the list. A picture from a folder is asked for by
  its number, never by a path. The addresses of the originals stay closed.
- **HTML**: `web/copy.html` is built by `vite.copy.config.ts` into one page with all scripts and styles in it (`web/dist/copy.html`, about 4.7 MB). The server puts the chat and its
  pictures into it. Its policy allows no connections, except pictures from the web when that is on in the settings.
- **PDF**: that page printed by Edge, Chrome or Chromium of this computer without a window, with a profile of its own. At `#print` all is unfolded and light.
  No frames are drawn there, so `copy.tsx` brings a `ResizeObserver` of its own for it: without one, charts have no width.
- The server listens on 127.0.0.1 unless `CALHARNESS_HTTP_HOST` or `CALHARNESS_HTTPS_HOST` says otherwise, so links open only on this computer, unless one is opened to the internet (below).

- **Who opened it** (`server/visits.py`, migration 048, `web/src/Visits.tsx`): visits, wrong passwords, downloads, tries after it was over, and programs that draw a card for a link (told by their user agent, counted apart). `link_visits` has one entry for each visit with the time, the browser,
  the user if one is signed in, and whether it came through the temporary address; for 30 days, at most 300 for a link. `link_days` has the sums, for as long as the link is there. The owner's own visits do not count, except at the temporary address, where nobody is signed in.
  A visitor is told by a hash of address and browser under a key of this run (`Visits.recent`), in memory only: coming back within half an hour is the same visit, and **no address is kept**. A `GET` writes nothing: it is noted in memory and written a second later.
  The owner is told in the bell, and with a notification and sound if those are on, unless `links.tell` is off. `links.seen_at` is when they last looked. The page asks for news every 20 seconds.

### Ways in from outside
Nobody has a right because of where a request comes from or what it says about itself, so this computer, the network and a tunnel or proxy of the user's own all use the same port in the same way: only a session counts.
Shared links on the internet are the exception, as they are for people without an account. They have a listener of their own (`server/public.py`).

| Way in | Listener | What it gives |
|---|---|---|
| This computer | `127.0.0.1:8765` | everything, after signing in |
| Temporary address of Cloudflare | a free port, only while a link is open to the internet | the routes of shared links, and only for links whose owner opened them |
| A reverse proxy for shared links | `CALHARNESS_SHARE_PORT` | the routes of shared links, and only for links whose owner opened them there |
| A tunnel or reverse proxy the user runs | `127.0.0.1:8765` | everything, after signing in |
| Other computers of the network | the same, with `CALHARNESS_HTTPS_HOST` or `CALHARNESS_HTTP_HOST` in `.env` | everything, after signing in |

- **The temporary one** is a Starlette app of its own (`Public.app`) without the routes of CalHarness, so there is nothing to forbid. It drops who is signed in: the listener is started by a request of the owner,
  and asyncio would hand their name on to everything that comes in there. One tunnel serves all opened links. It ends with the last one, with CalHarness, or by itself, and nothing of it is stored. Opening one takes the right to use the computer.
- **A reverse proxy of the user's own for shared links** (`public.Proxied`, `CALHARNESS_SHARE_PORT`, `_URL`, `_HOST`, `_PROXY_HTTPS` in `.env`): the same app as for Cloudflare (`only_shared`), on a fixed port. The domain is what links there start with, and what `Host` and `Origin` have to be; `_HTTPS` says how the proxy is
  reached from outside (`_USE_HTTPS`: how the proxy reaches this port, with the certificate of `certificate.py`, for one on another computer), so whether the address and Origin are `https` and cookies `Secure`. A wrong `Host` gets a 421, and the log says once that the proxy has to pass it on. Which links are open is kept (`links.proxied`, migration 049), so it stays after a restart. Both ways can be open at once. If the port cannot be used, the rest works.
- **The password of a link** opens that link alone, for a day: its text and only the pictures that its own list names. The cookie holds a random value for the path of this link, and its hash is kept in memory (`Links.opened`) with the time it ends. Each picture asks again, so it ends
  at once when the link is removed, is no longer open to the internet, or gets another password, and for everyone with a restart.
- `pycloudflared` only fetches the program, from Cloudflare's releases on GitHub (the newest, and without a checksum); one that is installed already is used instead. We start it ourselves, since the package neither reads on after the start, so the program stands still
  once the pipe is full, nor waits with a limit. It gets an empty `--config` and no `TUNNEL_…` variables, or it would take those of a tunnel the user runs. On Windows it is tied to CalHarness, so it also ends with a crash.
- **The network** (`CALHARNESS_HTTP_HOST=0.0.0.0`, or one address of this computer): plain HTTP, so passwords and chats can be read by whoever listens in; CalHarness says so at the start. Browsers give the clipboard only to HTTPS and localhost,
  so `clipboard.ts` falls back to the old way of copying. Pictures cannot be copied there, and there are no notifications.
- **Installing the page as an app**: `App.manifest` (`/app.webmanifest`, open to all, with the title of the server) and the PNG icons in `web/public`. Browsers only offer it over HTTPS whose certificate the device trusts, or on this computer. Shared chats have no manifest.
- **HTTPS** (`CALHARNESS_HTTPS=1`, `server/certificate.py`): a second listener (`Beside`) with the same app on a port of its own. The first one is only for this computer then, and a tunnel on it: `ToHttps` sends on whoever reached another address of ours,
  except for `/calharness.crt`. CalHarness is a small authority (`data/https/authority.*`, 10 years), limited to private addresses, local endings and the names it was asked for, and signs `server.*` (397 days). At each start that one is made anew when a name or address
  is missing or it ends within 30 days; devices need nothing for that. The authority only changes when a name is added that it may not sign. An address that changes while it runs counts after a restart.
  At `127.0.0.1` cookies are not `Secure`, or the same browser could not sign in over HTTP there any more. With `CALHARNESS_HTTPS_CERT` and `_KEY` there is no authority.
- **A tunnel or proxy of the user's own** has to pass on the Host header, because `OwnPages` (`server/security.py`) compares it with the Origin of each change. Any name is fine: a foreign one that leads here (DNS rebinding) has no cookie.
  A page that was opened over HTTPS says so in its Origin, and then gets cookies that are `Secure`.
- A name server that is asked for a new address too early says no and may remember that for half an hour. So `_wait_for_name` asks Cloudflare itself over HTTPS until the name is
  known, and only then this computer. If only this computer does not find it, such as behind a VPN, the link says so. `again` opens a new tunnel for the same links.

## Files and commands

`server/files.py`, source `files`. A chat whose workspace has no mounts gets no tools from it.

How others do it (read on 26 Dec 2026: the pages on permissions and security of Claude Code and Codex, and that on MCP of LM Studio; the page of OpenCode was not
found): Claude Code reads inside its folders without asking, asks for changes and commands, checks both the path and where a link leads, and has protected paths
that are asked about even when edits are allowed. Codex relies on a sandbox of the operating system. We have no sandbox, so risky commands are asked about even where commands are allowed.

- **Paths** start with the name of the mount. `resolve` refuses `..`, network paths, streams and device names, follows all links and then checks that the end is
  inside the mount. A mount whose own path has become a link is left out. Walking through folders follows no links or junctions.
- **Access** are three flags, any of the letters r, w and x, and none brings another along. Those of the mount (`mounts.access`) are what a new chat in it starts with.
  Each chat then has its own (`chats.access`, by mount), so a later change of the mount does not reach chats that exist. `NEEDS` in `files.py` says what each tool
  needs; an edit needs r and w, because it finds out what is in the file. An agent never has more than its chat.
- **What a place hands down**: `folders.access`, `folders.system_prompt` and `mounts.system_prompt` are NULL until the user sets them. Then the nearest one counts: folder, the
  folders around it, mount, workspace, general settings (`workspaces.place_access`, `store.settings_for`; on the page `inherited` in `Access.tsx`). Access counts for new chats only, a prompt
  from the next message on. A folder that goes to another mount, or whose mount goes, loses its access: it was meant for other files. Changing it takes the same rights as changing the mount.
- **Asking for a folder**: a chat that lies in no mount starts with no access at all. When a call needs a flag that is missing, `Files.ask` puts that into the question: only this time,
  or for this chat. A full path outside all mounts can be asked for in the same way; the folder of the file is then opened, and kept in `chats.access` by its path. The tools and
  the text about mounts do not change with the flags, so a yes in the middle of a chat does not make the model read everything again. Taken out of a mount, or moved to another
  one, a chat loses what it could do in the first (`workspaces._moved`).
- **Dragging** moves chats and folders anywhere in the workspace, a folder with all that is in it, but not into itself. A chat that comes into another mount starts with the flags of
  that mount and loses those of the old one, and the page says so. Resting on a folded part opens it.
- **The list** has parts that fold: each mount, the folders, and the other chats by age. What is folded is kept in the browser.
- **Removing a folder** moves what is in it one level up. With the box ticked its chats are deleted instead, each the same way as alone, so files that nothing uses any more go too.
- **Choosing a folder**: `GET /api/browse` lists the folders in a folder, without files, hidden ones or network paths. `POST /api/mounts/{id}/open` opens the file explorer
  at the path in the database; the page cannot name one.
- **Secrets**: `.env`, keys and the like are left out of a search, and reading one asks each time.
- **The flags are the permission.** Where a chat has the flag, the tool runs without a question (`Tool.free`), unless the user set the tool to ask. Still asked about each time
  (`Ask.needed`): deleting a file, files in `.git`, `.vscode`, `.github` and others that programs run things from, files that hold secrets, and commands that `judge.risky` knows
  by their words (deleting, admin rights, passwords, publishing, this app's own address …) or that are very long. `run` refuses such a call that nobody was asked about.
- **Changes** that are asked about show a difference (`Ask.diff`). `keep.seen` has the hash of the file, and it is not written when the file is another one by then. A file keeps its
  encoding and line ends, and is replaced in one step.
- **Commands are not kept in the folder**, and a list of words cannot catch every harmful one. The Execute flag says so where it is given. They run in PowerShell or
  bash without input or a window, with a time limit, and end with all they started when the time is over or the reply is stopped. Something that a command
  deliberately leaves running is reported, not stopped.

- **Plan first** (`server/plan_first.py`): the third value of `approval`, `plan`. `verdict` holds a call back in `agent._run_calls`, whatever the model was told and whatever is allowed: tools of the app
  that are not in `LOOKS` are refused, so a new one is refused until it stands there. Tools of a server or a plugin go the usual way when they say that they only look (`readOnlyHint`, `"looks"`), and
  the user is asked about the others each time. The model hears of it with each message (`plan_first` in a context part) and once when it is off. A plan is an ordinary reply: `POST /api/chats/{id}/accept` sets
  `approval` to `ask` or `auto` and starts the turn that carries it out. Agents of the chat always have its `approval`, and a goal waits while it is on.
- **Auto-approve**: see AUTO-APPROVE.md. `agent._judged` runs beside the question to the user, and the first answer counts. `Ask.auto` says that a question may be answered this way.

## Changing files (`files.py`, `seen.py`, `patch.py`, `undo.py`, `project.py`)
**Only what was seen is changed.** Each result of a file tool carries hashes of its files in `data.seen`. A change needs the hash of the file as it is now to be the last one that is *still in the
context of the model*. So it works by itself after compaction, on another branch and in agents, and nothing is stored for it. To replace a whole file, all of it must have been read. When something
else changed the file, the refusal says what (the older text is kept in memory only, 16 MB at most), and that counts as having seen it.

**Patches** have the format of Codex. All files are worked out in memory first, and written all or none. Lines are found by what is in them. Spaces at line ends and one same wrong indentation
are let pass, everything else is refused with the nearest real lines. Deleting a file is always asked about. All files of one patch are in one mount.

**Undo** is off unless it is turned on (`undo_files`, also per chat).
- There are **no copies of files**: one row per change with the replaced lines, compressed, and the hashes before and after. All rows together have a limit (`undo_mb`), the oldest go first.
- Going back over many changes is worked out in memory and writes each file once at most. A file that something else changed since is left alone, and the page says so.
- What a command changed is not known, so it is not covered.
- Others keep more: [Cline](https://docs.cline.bot/core-workflows/checkpoints) commits to a hidden Git repository after each tool, [OpenCode](https://opencode.ai/docs/snapshots/) keeps an internal
  Git store, and [Claude Code](https://code.claude.com/docs/en/checkpointing) covers only its own file tools too.

**Writes to the disk.** A reply that is being written is saved every 2 to 30 seconds, by its length, instead of twice a second, and not each time a tool call merely begins. A crash of the
computer can cost those seconds of text. In a test (20 seconds of text below 200 KB of tool results) the program wrote 0.5 MB, where it was 10.5 MB before.

**Project instructions:** `AGENTS.md`, else `CLAUDE.md`, at the top of the mount a chat is in. The text goes into the start of the prompt, so it is kept with the chat (`project_notes`) and read
again only when the chat is compacted, moves to another place, or the user asks for it in the settings of the chat. It is worded as a file of the project that cannot allow anything.

## Documents and long texts

- `server/documents.py` takes the text out of PDF (pypdf), Word, Excel and PowerPoint files (their XML, without a library). It is a text file from then on: the
  original is not kept, and its name gets `.txt` or `.md`. A scan has no text and is refused with that reason.
- A text longer than `attach_limit` (60,000 characters) is whole only in the Library. The message keeps the start and `size`, and the model is told the id. It reads
  on with the Library's tools, or with `read_attachment` when the Library is off for the chat. An export puts the whole text back.
- A chat that is not saved has no Library, so it always sends the whole text. It is shortened when the chat is kept.

## Loading models, and variables

- `server/models.py` loads and unloads through the class of the program (LM Studio: `POST /api/v1/models/load` and `/unload`). Only a click of someone who may (`load_by`) does this, never the
  app or a tool. It is refused while a reply is written. What is left out of the options is decided by the program. The last choice per model is in `load_options`.
- `server/variables.py` fills in `{{date}}` and the like in the system prompt. Every value comes from the chat itself (`created_at`, its model), so the prompt stays
  the same for as long as the chat lives. A copy of a chat keeps `created_at` for that reason. Unknown names stay as they were written.

## In the terminal (`tui/`)
A second client of the same API, in Python with Textual. It imports nothing of `server/`, so whoever changes a route, an event or a part of a message has to look there too: `tests/test_tui*.py` run it against the real server. The groups of the context and their colours in `ContextBreakdown.tsx` are there too (`GROUPS`). New themes go into `tui/themes.py` as well, a test compares them. A new setting goes into `SECTIONS` of `tui/settings.py`, and a new kind of field for plugins into `PluginPage.field_of` of `tui/tools.py`. Textual starts tasks at once in a real terminal but not in its tests, so `play` in `tests/test_tui.py` turns that on: work that starts itself again only shows that way. Everything else is in TUI.md.

## Settings before the start, and releases
- `.env` in the main folder: `CALHARNESS_PORT` and `CALHARNESS_DATA`. What the start itself sets counts more. `CALHARNESS_ENV` names another file, which then counts in place of this one, and paths in it start in its folder (`place`), also `data`. `.env.example` is the version for others, with each setting once, which a test checks. Names from before (`RENAMED` in `config.py`) still count, and the start says which line to change. The start prints which file, data folder and database it goes by and where each setting comes from (`about_start`), and names other databases beside a data folder that has none.
- **Starting and stopping** (`server/running.py`): one server for a data folder, held by `running.lock`. Page and terminals only connect. `calharness web` (also `start-web`) runs `python -m server --background`, which starts the starter without a window
  and writes what it says to `data/server.log`. `calharness serve` (also `start-server`) runs `python -m server --window`: the server in the window at hand, which ends with it. There T opens the terminal in a new window and B the page (`OPENS` in `starter.py`, `show` in `running.py`). A terminal starts it with `--ends`: then it ends 20 seconds after the last terminal and 150 after the last page, never during a reply, a picture, a background task or while links are open to the internet.
  `Life` counts requests for that, so whoever wants to keep it alive asks for something now and then (`tui/server.py`, `App.tsx`). `web` while such a one runs makes it stay, and `serve` only says that it runs.
- **The command** is in `bin/`, a folder for PATH. Alone it opens the terminal, for which `tui/packages.py` fetches the packages the first time. No other command needs them.
- The commands and the server talk through files in the data folder: `running.json` (what the server says of itself, once a second when it changed) and `running.word` ("stay", "stop" or "restart"). So whoever can use the folder can stop it, and HTTP has no door for it.
- **The icon** (`server/tray.py`) is a program of its own that only reads and writes those files. The title and the addresses in its menu come from `doors` in `app.py`, looked at every five seconds. "Rebuild the page and restart" runs `scripts/build_page.py --strict`, writes to `data/page.log`, and is only there with `web/src`. Windows by `pystray`. Linux by StatusNotifierItem and dbusmenu over D-Bus (`tray_linux.py`, with `jeepney`), as `pystray` has no menu there without packages of the system. None on macOS.
- **The page is built at each start** (`scripts/build_page.py`, about 4 seconds), called by `calharness web` where `web/src` is there, so not in a release. In the window of `calharness serve` only B builds it, when its source is newer. The restart in the app does not go through it. pnpm first, for the lock file is its own, then npm, yarn, bun; `CALHARNESS_PAGE_TOOL` names any other.
  Packages are only installed when `package.json` or the lock changed (`node_modules/.calharness.json`). Install scripts are off for every tool, as one package reports its installation. When the build fails, the page from before is used and that is said. yarn does not fetch peer dependencies, so those of OpenUI are named in `package.json`.
- `THIRD-PARTY-NOTICES.md` is made by `scripts/notices.py` after a change of packages. A test and `publish.py` notice when it is old. The pictures of README.md come from `scripts/dev/readme_pictures.py`, with made-up chats and a made-up monitor. For the ones with Forge, `readme_live.py` runs first, with a yes from the user: Forge really makes the images, from a prompt by the user's model (the mountain lake) or one written in the script (the mixer and the four versions).
- `publish.bat` builds the page and runs `scripts/publish.py`, which packs a fixed list of files into `release/CalHarness-<version>-<commit>.zip`, with its files at
  the top and no folder around them. The version is in `web/package.json`. `-changed` at the end means that files were not committed. The release carries
  `server/release.json`, which the About section shows. Without it `server/version.py` asks git, once at the start. It stops if it finds the builder's name in a path, their mail address, or data. **A new folder that the app needs must be added to its list.**

## Importing chats
- `server/lmstudio_chat.py` turns a `.conversation.json` of LM Studio into the shape of our own export, so both go through the checks of `transfer.read_file`.
  The format, learned from one sample made for this: `messages[]` with `versions[]` and `currentlySelected`. A user version has `content[]`. A reply has
  `steps[]`: `contentBlock` (a thought when `style.type` is `thinking`; or `toolCallRequest` / `toolCallResult`, joined by `callId`), `toolStatus` (outcome and
  time) and `requestConfirmToolCall` (the user's answer and changed arguments). `genInfo` has the model and numbers. Unknown steps are shown as code.
  LM Studio keeps one line of messages, so what follows belongs to the selected version. Files are only named there; their real format was not in the sample.
- **Our own files** (`server/transfer.py`): `chat.json` with the chat, its sub-agents (`agents`) and everything in the messages. As a ZIP file the pictures lie beside it in `media/`, as they are.
  As one JSON file they are in `media` as Base64. `GET /api/chats/{id}/export` gives the chat and the sizes of its pictures to choose from. `POST` there takes `left`: message ids, parts (`id/2`), ids of
  sub-agents and names of pictures. `transfer.without` takes them out, on import too. A picture that is left out leaves no address, or it would be found again where it still exists.
- The page reads ZIP files itself (`zip.ts`) and sends the pictures one by one (`/api/chats/import/picture`), then the chat. So nothing is kept on the server while the user chooses.
- A chat with its pictures may have 64 MB (`MAX_IMPORT`). Beyond that it takes `anyway`, which only counts from administrators.
- Ids are new after an import. A call that started a sub-agent, and the task of one, point at the new ones (`_rejoined`), or at nothing when that chat did not come along.
- `POST /api/chats/convert` only converts. The page shows the result (`PickChat.tsx`, also used for exports) and imports what is ticked.
- **Post processing** (`Background.catch_up`): title if there is none, recap, and summaries for all replies, those on screen first. It uses the summary model
  or one that is loaded, never the model of the file, which would load it. A new reply interrupts it and it goes on after that, also after a restart, see "Work that was cut off".

## Slash commands
- **Which gets a slash**: what acts on this chat or on what is being written (`/pin`, `/auto`, `/compact`). The look, windows, workspaces and users are only in the palette. Their names after a slash open it there.
- A command of the palette with `slash: ["name", "another name"]` can also be typed in the message box. One with `ask` or `list` becomes a chip and takes what
  follows; the others run at once. `slash.ts` reads the text and holds no state, so a draft survives a reload. `/usr/bin` is text.
  A slash and one word is never sent, also when no command has that name: the list says so and offers to send it. A space before it makes it text at once.
- Plugin commands get their id as name. The first command with a name wins, so a plugin cannot take over one of ours.

## Marks of LM Studio
- `server/marks.py`: LM Studio puts `__LM_STUDIO_INTERNAL_…_REASONING_END_…__` between thought and answer for itself. A copy of it can reach us in a reply or a
  file. `Marks` removes it from a stream, however it is cut, and says where a new block starts (`break`) or that all before it was a thought (`retag`).

## Chats that are not saved

`server/db.py` has a second connection to a database in memory, with the same tables from the same migrations. The shared ones (`SHARED`: settings, permissions,
requests, energy) are removed there and found in the file, which is attached as `disk`. So the code for chats works for both without knowing.
- Which one is used is a context variable, `unsaved`. `WhereItLives` in app.py sets it from the id in the address of a request, and tasks inherit it. Code that has
  to see both uses `db.run_both`.
- `chats` has three more columns there: `temporary` ("chat" or "aside"), `origin` and `starts_after`.
- An aside is a copy of the open path, so that the model has it in its cache. The page shows only what follows `starts_after`.
- Images are files. They are deleted with such a chat, also when the user keeps unused files, and when the app closes.
- A new table must be put on one side. `test_every_table_is_shared_or_in_memory` fails until that is done.

## Components of plugins

`web/src/pluginUi.ts` loads the script of each plugin that is on from `/api/plugins/{id}/ui/{file}`, hands it the kit and extends the OpenUI library with what it gives
back. The server only hands out the two files named in plugin.json, and only while the plugin runs. How to write one is in PLUGINS.md.

### Image prompts (the Forge plugin)

- A `forgeui` block has `<positive>`, and if needed `<negative type="append|prepend|set">`, `<title>` and `<ideas>`. `parse` in `plugins/forge/ui.js` and in `plugin.py` read it alike: change both.
  Blocks without tags and the labels `forgeui.positive` and `.negative` of older chats work as before.
- The page makes an `ImagePrompt` of it (`PluginView.tsx`). Blocks in markdown have no number, so what the user changes in one is kept under a hash of its text (`blockId`).
- A job belongs to a message (`extras`) and to the component that started it (`source`), so the picture comes back to its place, also when the page was closed. `Extras.tsx` leaves out
  below the reply what a component shows itself (`ClaimContext`).
- Progress and Forge's preview are asked for every second while a job is on screen, at `/api/messages/{id}/progress`. Nothing of it is saved.
- **What the user wants the model to see** has `wanted` (`store.share_extra`, also while it is made; `put_extra` keeps the choice when it is finished). `Agent._give_pictures` looks before each step of a reply
  and puts what is new in `run.parts` as `image` parts with `given`. `assistant_messages` sends those as a message of the user behind the results of the tools, as a reply cannot hold pictures. `run.has` are the ones that came with the question.
  Text that is being written is not cut off for it: a picture that is finished then waits for the next step, or the next message. One that was stopped is not given.
- **Deleting a picture** does not wait for a reply (`drop_pictures`). `_delete_files` waits for it, since the reply may still read the file and saves its own parts at the end, so they are cleaned once more.
- **A picture that was stopped or failed** keeps what there is of it: the last preview, or the larger one that Forge hands over when it is interrupted. The result stays an `error` with "Run it again", but has `images` and `partial: true`,
  so it has a `#forge:` name, a place in the Library and all buttons. Ask `tags.usable(extra)` and not `status == "done"` when it is about whether there is a picture. It is hidden from the model until the user names, attaches or shows it, and then
  `tags.unfinished` says what it is. "Run it again" makes another picture beside it. When CalHarness is closed while a picture is made, nothing of it is kept.
- "Generated" (`MadeView.tsx`) shows the `extras` of a chat (`/api/chats/{id}/made`) or of all chats in the workspace the user sees (`/api/workspaces/{id}/made`). It asks again every few seconds, since
  other chats tell the page nothing. An index holds the few messages that have some.
  What is being made or waits always comes, whatever `limit` is, or a long queue would hide the finished ones. `MadeQueue.tsx` draws the top of it: the one at work in a frame that keeps its height, and a line for each that waits.
  `useProgressOf` asks once for each message, not once for each picture.
- **The queue of pictures** (`server/line.py`): Forge has one of its own that nobody can change, so it only gets the next picture when ours before is done. What somebody starts in Forge itself goes in between, and ours then waits for it there.
  Users move only what is theirs (`POST /api/made/move`), by swapping places among their own, so nobody else waits longer. `POST /api/made/pause` holds back what the user has waiting, not the one at work. After a restart the user is asked whether to go on with what was waiting (`/api/unfinished`). It comes in the same order and is still held back (`made_order` and `made_paused` in `settings`).
- **When each is done** (`server/times.py`, migration 060): `made_times` keeps the last 20 times of each kind, and 2000 for a plugin. It has a hash of the kind and the seconds, and nothing about the picture or who made it, so it stays when a picture is deleted.
  The usual time is the average without odd ones: those further from the median than three times the usual distance from it (MAD), and at least 15 %. A kind that was never made takes the last 50 of any kind and says so (`rough`).
  `/made` gives each one `turn`, `takes` and `ends`. The time a result keeps (`seconds`) is only the making. Until migration 060 it had the waiting in it.
- **Suggested messages** (`Suggestions.tsx`) are lines with `role="button"` and not buttons, so that their text can be selected. While the mouse is down, only the line where it went down can be selected.
- **Stop**: Forge's interrupt hits whatever it works on, whoever started it. So it is only sent while Forge says that our own picture is the current one. A picture that still waits cannot be taken out of its queue:
  the card says "Stopped" at once, and `drop` interrupts it when its turn comes. If CalHarness is closed before that, Forge makes it.
- **Forge's API has all a preset needs**, so there is no extension for Forge: checkpoint and modules through `override_settings`, which Forge puts back afterwards, and Shift as `distilled_cfg_scale`.
  Forge silently leaves out names it does not know and uses another model. `settle` looks them up first and says so instead. With hires fix it needs `hr_additional_modules`, or it fails.
- Types of models: `usual` and `only` in `plugin.json` hold what Forge's `modules_forge/presets.py` has for each of them. Forge finds out itself what a checkpoint is, so the type only fills empty
  fields and hides others. PiD is not in the list, since Forge refuses to make a picture from text with it. **Only Anima and SDXL can be tried here. The others are from Forge's code.**
- Wan: `batch_size` is the number of frames. The API sends each frame as a picture, and never the video, so `moving` puts them together. Its low noise model goes in as the refiner.
- ADetailer has no route that runs it. It goes along as `alwayson_scripts: {"ADetailer": {"args": [on, skip the picture, {…}, {…}]}}`, with one object for each thing to find; what is left out of one has
  its own default, and unknown names are refused. Forge drops all objects beyond the tabs on its page ("Max Tabs", up to 8), so `room` asks `/sdapi/v1/script-info` and the result says it. `/adetailer/v1/ad_model` lists its models, also without `--api`. Where it does not answer, the step is left out and the result says so.
- **The size the model asked for** (`wished` in `plugin.py`, and the same in `ui.js`): exact (rounded to 8), a name from the list (`_called`; never its id, which means another shape in each list), a ratio or a shape. A ratio takes the entry with that ratio in the user's size list for that kind of checkpoint, else the same area as the preset, rounded to the step of the list. Too large (`megapixels`) or senseless is an error that says what is allowed, never a smaller picture without a word. With another size than the preset's, hires fix goes by its scale (`by_scale`), as its fixed size has the old shape.
- **HR behind a size** (`asks_hr`, in `ui.js` `asksHr`) turns on the hires fix with the fields of the preset, also while it is off there. `recommended` of a preset holds such sizes, and the model reads them where it reads the size.
  In the card "Hires" then says "As the model chose", and "On" is the same by hand.
- **The quality the model asked for** (`in_quality`, in `ui.js` `qualityAsked` and `sized`): a name from the user's list. The usual one ("Recommended") changes nothing, so a preset always keeps its size. An exact size goes before a quality.
  The model reads the size and ratio of each preset (`_size_in`) in its instructions, in `list_presets`, at the tool and in what `generate_image` answers.
- **An edit** keeps the shape of its picture at about 1 megapixel, unless a size or quality is named (`size_of_edit`). In another shape, Flux.2 Klein gets the picture uncut and fills the new space. Anima needs it in the size of the result, so its edges are cut.
- **Seeds** are chosen by CalHarness and saved with the whole request before Forge gets it (`prepare`), just as Forge does it in `get_fixed_seed`: any number below 4294967294, whatever the prompt says. So a
  picture that was cut off can be made again. On the real Forge a second run was the same to the pixel with Anima, and once a little different with Illustrious (4 of 255 on average), which comes from the graphics card.
- With a variation above 0, Forge keeps the seed for all pictures of a batch and counts up the variation seed instead.
- `PromptSet`: `Together` in ui.js draws the settings of all its prompts once. It writes them into the saved settings of each card (`KEPT`), so there is no second place for them, and the terminal reads them as before.
  What most cards have is shown and changed there, and a card that differs keeps its own. A prompt of a set is only compared with an earlier one of the same id or title that shares half of its words.
- `n_iter` is "Batches" and `batch_size` "Batch size". Forge puts a grid before the pictures if there are several: `info.index_of_first_image` says so, and it is left out.
- **Ids**: `<id>` names a prompt within its chat. A prompt is only compared with the latest earlier one of the same id. Without an id the title and the wording decide.
  The comparison only reads: an earlier card never changes. A card keeps showing the preset it was made with.
- `generate_image` lets the model start Forge. The setting "When the model wants to make an image" decides whether the user is asked.
- **Sets**: a `<set>{…}</set>` in a `forgeui` block, or `sets` in a call, is a change to the main prompt: `replace`, `add`, `size`, `quality`, `preset`, `negative`, `seed`, `count`, or a whole `positive`. The rules are in `changed` and `runs_of` in `plugin.py`,
  and in `changed` and `runsOf` in `ui.js`: change both, `tests/forge_sets.json` holds the cases for the two. One set is the same as none, so it becomes a plain block.
  - `_plan` works out all pictures of a call and finds every mistake before anything is queued. A call without `from`, `sets`, `replace`, `add`, `seed` or `count` never gets there (`_by_sets`): it goes the way of before, and `tests/forge_today.json` checks that calls and blocks from then still give the same.
  - Each set is a job of its own with its own id, started in the order of the presets, so Forge loads a model only once. Jobs of one press have the same `press: {id, of}` in their data: the review waits for the last of them (`_all_of` in `server/plugins.py`), "latest" means all of them, and `wait_for_picture` without an id waits for all.
  - A finished job keeps its text and data as `job`, which is what `from` reads. For older pictures it takes what the Library knows. The page never gets `job`.
  - A prompt only goes to another type of model if both are written alike (`_alike`: SD 1.5, SDXL and Anima). Otherwise the set needs a `positive` of its own.
  - **Edits** have them too: a set of `edit_image` or of a `forgeedit` block can have other `pictures`, words to `replace` in the instruction, or a whole `instruction`. `edits_of` and `editsOf` do it with `runs_of` and `runsOf`, and the card is the same `Sets`. `_planned_edits` checks all before anything starts.
    A call without `sets` and `count` goes the way of before (`_several`). Of edits started together, only those of the same picture count as its newer versions (`line` in `_set_of`).
- **Folding all of them**: `foldAll.ts` keeps what was said for all blocks and all pictures of a plugin, by chat, in the page only. A block or its pictures ask `useTold` first and their own state second. A press writes down that this one has gone past the last order (`goOwnWay`). Plugins join in with `ui.folding` and `useFolded`.
- "From a picture made with Forge" reads the text Forge writes into its files. The prompt belongs to that picture, so `read` gives it back under `offers` and `EntryList` only shows a button below the field (`load` in plugin.json). Offers are never saved.

## Starting again

- `python -m server` runs `server/starter.py`, which starts the server as `python -m server --child` and waits. **Ctrl+R** in the terminal, or "Restart CalHarness" under About (only admins), starts it again with the files as
  they are, and with new requirements installed as `start-web.bat` does it. The browser is not opened again; the page asks `/api/about` until `started` is another time, and then loads itself anew.
- The starter closes the server's input to end it. So the server also ends when the starter is killed. If it has not ended after 20 seconds, it is killed. Programs the server starts get an empty input.
- The server ends with exit code 75 when it wants to be started again. If the new code cannot start, the starter says so and waits for another Ctrl+R. A first start that fails ends, as before.
- The starter imports only `swap.py` of CalHarness, so it is itself only renewed by a new window.
- **Updating** (`server/updates.py`, `server/swap.py`): the server asks GitHub for the releases (all of them, since "latest" leaves out pre-releases) 20 seconds after the start and once a day, and keeps the answer in `data/updates.json`. Only the server that `main` starts does, so no test and no other use of `create_app` reaches the internet.
  - `update_channel` is "stable" or "prerelease". `newest` keeps the highest version of each, and stable ones count for both, so changing it asks nobody. The default is "prerelease" as long as there is no stable release.
  - "Update" (`POST /api/updates`, admins) fetches the zip, compares it with the SHA-256 that GitHub gives, unpacks it into `.update/new` beside the program and writes `.update/go.json`. Then it is a restart as any other, with the same question about what is cut off. `auto_update` (off) does the same without the restart, so the next start of any kind puts it in place.
  - The starter puts it in place while no server runs: `swap.begin` keeps the old files and a copy of the database, then copies file by file. `trial.json` stands until the new server listens (`swap.settle`), which also deletes the copies. If it ends with an error before that, `swap.back` puts files and database back, and About says so. Each step can be done twice, for a computer that is switched off meanwhile.
  - What only the old version had is deleted, by the list `files` in its `release.json`. `data`, `.env`, `.venv` and plugins of the user's own are never in a version (`swap.allowed`).
  - The starter that is running does the next update with its old code, so the files in `.update` must keep their meaning.
  - `CALHARNESS_DISABLE_UPDATES` leaves only looking by hand, which every user may do. `CALHARNESS_DISABLE_AUTOUPDATE` only locks `auto_update`. The starter reads both again before it puts anything in place.
  - A copy of the source is only told of it (`hindered` "source"). Two servers of one program folder: the other one needs a restart too.
  - Versions are compared as numbers, so `version` in `web/package.json` has to go up for each release, and the tag is `v` and that number.
- A restart cuts off replies and jobs and ends temporary chats, as closing does. The button says what would be lost, Ctrl+R does not ask.

## Pictures over the whole window

**All pictures** (`web/src/GalleryPage.tsx`, `gallery.ts`, `server/gallery.py`): `GET /api/chats/{id}/pictures`, `/api/workspaces/{id}/pictures` and `/api/library/pictures` give the same shape, so page and viewer do not ask where a picture is from. Width and height come from the head of the file, so nothing moves while they load. `GET /api/media/{name}/small` makes a small WebP when asked; only the browser keeps it, so there is no second file to delete. The page opens the viewer with the event `SHOW`, the viewer asks for more with `NEAR` and tells with `GONE` what was deleted. How a picture was made is `made` in `GET /api/media/{name}/file`, read from the file. `Fold` in `PictureInfo.tsx` is a part that folds and is remembered by its id, everywhere it is shown.

`PictureViewer.tsx` takes clicks on pictures in replies, attachments, tool results and the Library before anyone else does, so visual components need nothing of their own. It shows the
file as it is: `/api/local-image` never makes pictures smaller. "Follow up" uploads the picture and sends it with the text; for a file of this computer its path goes along as context.
Pictures that are a link or part of another button, and those smaller than 48 pixels, are left alone. Live blocks are closed frames, so clicks in them stay there.

Side by side (`Beside`): one picture stays, `at` is the other one, which the arrow keys and the small pictures change. Both fit in their half and share one zoom and position, as a share of each, so pictures of different sizes show the same place. Without another in the message it is the picture it was made from.

## Live blocks

A block labelled `html-live`, or `svg` with a drawing in it, is shown by `LiveBlock.tsx`. Plain `html` stays code. The model hears of it through the "live" section
in context.py, when visual replies are on Auto and "Live HTML and SVG" is on.
- The frame shows `server/live.html`, which gets the code in a message. Its policy (`LIVE` in security.py) gives it no origin and lets it load nothing. That it
  cannot go to another address itself is up to `frame-src` in the policy of the page around it.
- Pictures: the frame asks the chat page for each picture it names, by a path or by `/api/local-image` or `/api/media`. The page fetches it (`shownPicture`, so the same folders
  as everywhere) and hands over the bytes, which the frame shows from its own memory. The policy stays as strict as it was, and nothing of this is in the chat or goes to the model.
- It looks like part of the chat: clear background, the height of its content, and the colours, font and size of the look, also when that changes.
- `chat.send(text)` in a block sends a message only after a click or key inside the frame. Browsers do not say where the user clicked, so for five seconds after
  the user did something in the page itself, the text goes to the message box instead.
- While a reply is written, the block is drawn without running scripts. They run once when it is complete.
- `test_nothing_gets_out` tries to reach the page, the server and a listener outside in every way known here. Add to it when something new is allowed.

## Own words for plugins and MCP servers

`server/texts.py` keeps what the user says before, after or instead of a text that the model gets from a plugin or an MCP server. "What the model is told…" in the settings of each shows them. Only administrators can.

- **Which texts**: `prompt` and `ui.prompt` of a plugin, the notes of a server, and the descriptions of tools and of their arguments. Names, types and permissions are not among them.
- **Where it comes in**: the prompts of a plugin before its own `told()` adds to them, so parts that depend on its settings stay. Descriptions last of all, in `Toolbox`, so the user's words win over `tools()` of the plugin.
- **Where it is kept**: in the table of settings under `own_texts`, never in the files of the plugin. Each has the original it was written for (`base`), and up to ten earlier versions.
- **When the original changes** (more than spaces): the bell and the settings say so. `merged` puts both together when they changed different lines. Else "Merge in a chat" writes a request into the message box of a new chat. Models often put its answer in a fence that is too short for the code blocks inside: `splitReply` counts those and gives it one that holds.
  The code block of the reply has the label `own-text:<source>:<key>`, and its button puts the text into the window, where only saving makes it count.
- **The chat beside them** (`server/text_desk.py`, `DeskChat` in `OwnTexts.tsx`): an ordinary temporary chat with a desk (`Agent.desks`, in memory), and so with tools of its own (`request.own`): list, read, show what is changed as a diff, find and replace, write, back to
  the original. They change only drafts on the desk, so they need no permission, and nothing counts until the user saves. The page sends its drafts before a message and after typing (`POST /api/texts/{source}/desk?chat=`), and gets them
  after each call and at the end. Meanwhile the left side cannot be changed. "Take back what the model did" returns to the drafts from before the last message.
  **Three versions** of each text can be compared there: the original as it was when the user wrote theirs (`base`), the user's own with the drafts, and the original as it is now. `texts.regions` finds each place that differs and says whether the user, an update or both changed it;
  `merged` puts both together. The tools are `show_changes`, `three_way`, `merge_new_original` (a text with a clash is left alone and shown, unless told whose lines count), `use_version` (also earlier own texts) and `undo`. The model is told with each message which texts are changed (`Texting.notes`).
  All of it is a page of the main area (`#/texts/<source>`), like the monitor, and `AsideView` with `page` draws the chat as the open one is drawn.
  Its suggestions (`POST /api/texts/{source}/improve`, `suggestions.about_changes`) come from the diff between the originals and what is there now, saved or not. By themselves when the page opens and after an answer, if suggestions are on and the model is loaded; otherwise by a button.
  Those that would rename the label of a block or a tag are left out in code, as models propose that whatever they are told.
  This chat has no other tools, visual replies or plugin prompts, so that the model does not follow the texts it works on. Find and replace keeps to whole words and the same letters unless told otherwise, and says what it left:
  labels such as `forgeui` are read by the plugin.

## Compressed pictures
- `server/compress.py` makes a JPG of a PNG. **The address and the name never change**: `/api/media/<hash>.png` stands in messages, versions, links and texts, and nothing is rewritten. Behind it is
  `<hash>.png.jpg` then. `media.find` says which file there is and of what type, `media.name_in` which name a file on the disk has. Nobody else may look for a picture by its name in the folder.
- By hand for one ("Compress" in the viewer and the Library), for all made pictures from the settings, or by itself (`compress_pictures`, off by default) once a picture is `compress_after` hours old, no reply runs and
  nobody did anything for two minutes. By itself and "all" only take what a plugin made. A user can only compress what is nowhere but in their own chats and Library.
- What was written in the PNG goes along twice: `parameters` in EXIF `UserComment`, where Forge writes it in a JPG and other programs look for it, and all texts of the PNG in a comment of the JPG, which
  `picture_info.read` reads as if it were the PNG. Text hidden in the pixels is read first and kept the same way. If the result does not read the same as before, the PNG stays.
- It also stays a PNG with transparent parts, below 60 KB, or if the JPG is not below three quarters of it. Those are remembered in `pictures_kept`, so that they are not tried again.
- The JPG is written beside the PNG and put in place in one step. The PNG goes 10 seconds later, or at the next start (`media.settle`), so stopping in the middle loses nothing.
- A download is called `.jpg`. An exported chat names a compressed picture by the hash of its JPG, as whoever reads that file goes by what is in it.

## The prompt of a picture

- `server/picture_info.py` reads how a picture was made out of its file. The formats of the programs are known by `sd-parse` (MIT, pinned, only called there). Text hidden in the lowest bits of the pixels (`stealth_pnginfo`, `stealth_pngcomp`, `stealth_rgbinfo`, `stealth_rgbcomp`) is read by code of our own.
  A PNG whose text would become larger than 16 MB when unpacked is left alone. Whatever goes wrong with a file, it only has no prompt.
- `server/picture_prompts.py` looks every few seconds for pictures of the Library that were not looked through, reads them one after the other in a thread, and notes that in `picture_info` (migration 041). What it finds goes into `library_items.made`, where it also is for pictures made here, with `read: true`.
  So the page, the search and `library.how_made` have it. The summaries of the Library still do not get it, as a model would only copy it.
- The browser draws large photos again before it sends them, which loses such text. `mayHavePrompt` in `upload.ts` leaves every PNG as it is, and a JPEG or WebP that shows signs of a prompt.
- **`view_image_with_prompt`** (`server/builtin.py`, beside `view_images`) takes ids (`#forge:`, `#img:`, `#lib:`), paths and addresses. Paths go through the same check and the same question as those of `view_images`. For ids it takes what is kept, and reads the file only when there is nothing.

- **An attached picture** is read at the upload (`attachments.with_prompt`), as the search in the background can be later than the message. The part of the message then has `prompt`, a short text (`picture_info.brief`), and
  `told` once the user switches it on with the mark on the picture (`PromptMark` in `Attachments.tsx`). It is off at first: a model that has the prompt tends to repeat it in place of looking. `prompt.made_with` puts it before
  the picture, as information of the file. For a sent message it is `PUT /api/messages/{id}/whole` with `told`, and the model reads the chat again from there.

## Fork with edits (`server/rewriting.py`)
- `/fork-with-edits` copies the chat at once (`store.copy_chat`), and only the copy is worked on. `chats.rewrite` holds the phase, the instruction and the rules, `rewrite_items` one row for each text with what it becomes (migration 044). The original is never written to.
- The page is the panel `web/src/RewriteView.tsx` beside the chat. While the model answers, `_ask` publishes `rewriting` events with all it has written so far, at most every 0.4 seconds, and `useChat` hands them on as an event of the window, so that the chat itself does not draw again. What the user leaves out is `off` in `chats.rewrite` (`leave`). A word can be taken back (`word`) in the texts where the app only replaced words (`only_words`). `further` begins with what is taken.
- Phases: `scan` (the model says which texts are touched and writes rules), `ready` (the user changes both), `work` (each touched text is written anew), `review` (a diff for each), `done`. Find and replace makes its rows without a model and starts at `review`.
- A text goes to the model in pieces of 3,000 to 14,000 characters, cut between paragraphs and code blocks (`pieces`), with the rules and up to 6,000 characters of what came before it, already rewritten. That is why the chat can be longer than the context, and names stay the same. New names come back as `<rule>`.
- **All of a step is one conversation** (`Talk`): new texts are added at its end, so the model server keeps what it has read, and names stay the same. When it is full it begins again with the instruction and the rules. Several short texts go in one request (`BATCH`).
  The model names pairs that are only a word for a word, and the app replaces those itself (`with_words`). Looking through all texts stays a pass of its own, as reading is cheap and it shows which texts the words settle. The numbers are in NOTES.md.
- The answer is places to change, the whole piece, or `<same/>` (`changed`). A place that is not there exactly once is not guessed: it is asked for once more as a whole, and after that the piece stays and says why. Ids of pictures that got lost are said too (`lost`).
- Every text is saved when it is done, so pausing, a server that is gone and a restart cost at most one text. It never goes on by itself after a restart. A reply in any chat goes first.
- `apply` writes what the user took, in one transaction. A text that is different by then than when it was read is left alone, and counted. Tool calls and their results are never offered.
