# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 2. Knowledge Base, as a part of the Library
The Library itself is there since 27 Dec 2026, see ARCHITECTURE.md.
- Asked for on 26 Dec 2026. Articles that the chats can search and open. A part of the Library with the same storage, ids and versions, not a second system.
- Tools: `kb_search` (words; gives id, title, a sentence and the place that matches) and `kb_open` (one article). An article is **cut short by default**, and
  the result says how long it is and how to go on: the next part (`offset`), one section by its heading, or `full` for all of it at once. `full` is refused
  with a clear reason when it does not fit in the context that is left.
- Articles come from the user (written, pasted, files) and, with approval, from the model. The user marks which knowledge bases a chat or workspace uses.
- Search with SQLite FTS5 first, as the chat search does. Embeddings only if that proves too weak, for they need a second model in the user's VRAM.
- **Later: a SKILL reader** on the same two commands. A skill is an article with a name and a description that the model always sees, and opens when it fits.

### 3. Chats that work together, and sub-agents
Asked for on 26 Dec 2026 as part of the library. Design in WORKSPACES.md, "Chats that reach each other".
- **Find a chat**: search by words, get ids and titles back.
- **Ask a chat**: like asking a sub-agent. It gets that chat's context and one question, and one answer comes back. The asked chat itself is not changed.
- **Send to a chat**: starts one turn there, as if the user had sent it. The message shows which chat it came from.
- **Sub-agents**: the model starts a chat of its own for a task and gets the result.
- **See them**: under their parent in the chat list, and as a card in the parent with the state, that opens the chat.
- **Never beyond the current workspace.** Workspaces do not exist yet, so all chats count as one; each function takes the limit from one place on the
  server, so that it holds when they come. A workspace will belong to a user.
- **A one-off question agent** (26 Dec 2026): the model gives a small agent one question, for example to search the Knowledge Base, and gets only its answer.
  A flag `with_context` lets it start from the whole chat as it stands: the notes of the last compaction and the messages after them. Without it, it starts empty.
  When it starts with context, the beginning of its request is the same as the chat's, so LM Studio's cache can be used again.
- Such an agent may compact when it gets long. **Its question is pinned** (`messages.pinned`), so it never forgets what it has to answer.

### 4. Controls for the model in LM Studio
- Load and unload from the app, with context length, batch size, flash attention, experts and where the KV cache lives
  (`POST /api/v1/models/load` and `/unload`). Show what a loaded model was given.
- Loading changes the user's VRAM, so only ever on a click.

### 5. Variables in the system prompt
- `{{date}}` and the like, with a list of them next to the box and a look at the result.
- The start of the prompt must stay the same, or everything is read again. So a value is filled in when a chat starts and then stays. The time of day is
  already sent with each message.

### 6. More kinds of files
- Upload files and large .txt files as attachments, beyond what fits in a request.

### 7. Workspaces, folders and the tools that work in them
One part, because the tools need the folders and the folders are of little use without the tools (the user, 26 Dec 2026). To be started without asking once
the parts before it are done. Described in WORKSPACES.md.
- Users and workspaces, and a folder tree for chats as in LM Studio, with nested chats. These folders only sort chats.
- Folders of the drive that are mounted in a workspace (WORKSPACES.md, "Mounts").
- Tools that work in the mounted folders: read a file, write or edit a file, search, run a command. Part of the app, beside the MCP servers.
- First look at how OpenCode, Codex, Claude Code and LM Studio keep this safe. At least: only mounted folders, checked on the server; writing and
  commands ask first; a difference to look at before a file is changed; a time limit and a stop for commands.

### 8. Other programs than LM Studio (stretch goal, the last part)
Asked for on 26 Dec 2026, not needed soon.
- Any address that speaks the OpenAI API: `/v1/chat/completions`, and plain `/v1/completions`, which the user called "/v1/autocomplete".
  With the plain one the app has to put the chat into the model's template itself, and tools need a format of their own.
- **Strata.** First find out what its API offers, and whether it has more than the OpenAI part. Not known yet.
- **LM Studio stays the main one.** What only it can do becomes optional and is hidden for a program that cannot do it, instead of failing: which models
  are loaded and their context length, loading and unloading, how far the prompt was read, statistics of a reply, its server log in the monitor, taking
  over its tool servers and chats. Where the context length is not told, the user types it in, because compaction and the meter depend on it.
- How: one small class per program with a list of what it can do. The rest of the app asks that list and never the name of the program.

## Not tried yet

Work that is finished but was only tested against stand-ins:
- **The user tests the Forge plugin by hand and asked that its automatic tests are not run (26 Dec 2026).** They were last run before the Forge folder
  setting and the plugin monitor were added.
- A real Forge: `forgeui.*` blocks, "Generate and review", the sliders for steps and CFG.
- Commands of the Forge plugin in the command palette, and the cost of electricity against a real meter.
- Automatic compaction at 80% on the real model. Only the "Compact" button was tried there.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The Library and the plan were tried on the real model once each (27 Dec 2026), without images and without a long text.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
