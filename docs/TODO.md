# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 1. Pinned messages and watching notes being written
- Asked for through the user's other chat on 26 Dec 2026 ("Compaction to CalHarness"). Its full message comes separately.
- Pins: a pinned message is always sent as it was: system, pinned originals, notes, then later messages. Before or after compaction, never sent twice,
  with a tint and a pin that is always visible. The number of pins is counted from the start.
- Watching: a panel at the right with the phase, the time, the thoughts and the notes as they are written, also after a reload.

### 2. Library
- A **virtual file system** that the model writes to and reads from, like the Library of ChatGPT or the artifacts of Claude (26 Dec 2026). It lives in
  CalHarness's own data, never in the user's folders, so writing there cannot harm anything on the computer.
- **Attachments go there too**: long pastes, files and images, next to what the model made. One place for the user and for the model.
- **Every item has an id**, a name, a kind, a size and one sentence about it. After compaction the notes are followed by the list:

      Resources:
        Attached text 123fefecqwdw - <one sentence about it>

- **Tools**: list, read (a part of it, by lines), write, change, and **search like grep** (a pattern, with line numbers and lines around it).
- For the user: a view with search and previews, to open, rename, download, take away or attach an item to a message.
- Already there and to be moved over: `chat_files__read_attachment` and the list of attached texts after compaction (`server/compaction.py`).
- To decide: whether an item belongs to a chat or to the whole workspace. Suggestion: made in a chat, readable in the workspace, and never beyond it.
- Older versions of an item are kept, so that a bad change by the model can be undone. (Suggestion.)

### 3. Chats that work together, and sub-agents
Asked for on 26 Dec 2026 as part of the library. Design in WORKSPACES.md, "Chats that reach each other".
- **Find a chat**: search by words, get ids and titles back.
- **Ask a chat**: like asking a sub-agent. It gets that chat's context and one question, and one answer comes back. The asked chat itself is not changed.
- **Send to a chat**: starts one turn there, as if the user had sent it. The message shows which chat it came from.
- **Sub-agents**: the model starts a chat of its own for a task and gets the result.
- **See them**: under their parent in the chat list, and as a card in the parent with the state, that opens the chat.
- **Never beyond the current workspace.** Workspaces do not exist yet, so all chats count as one; each function takes the limit from one place on the
  server, so that it holds when they come. A workspace will belong to a user.

### 4. Tools for files and commands
- Read a file, write or edit a file, search, run a command. Part of the app, beside the MCP servers.
- They work in the real folders that are mounted in a workspace (WORKSPACES.md, "Mounts"), not in the visual folders that only sort chats. Until
  workspaces exist, a list of allowed folders in the settings takes that place, and becomes the mounts later.
- First look at how OpenCode, Codex, Claude Code and LM Studio keep this safe. At least: only allowed folders, checked on the server; writing and
  commands ask first; a difference to look at before a file is changed; a time limit and a stop for commands.

### 5. Controls for the model in LM Studio
- Load and unload from the app, with context length, batch size, flash attention, experts and where the KV cache lives
  (`POST /api/v1/models/load` and `/unload`). Show what a loaded model was given.
- Loading changes the user's VRAM, so only ever on a click.

### 6. Variables in the system prompt
- `{{date}}` and the like, with a list of them next to the box and a look at the result.
- The start of the prompt must stay the same, or everything is read again. So a value is filled in when a chat starts and then stays. The time of day is
  already sent with each message.

### 7. More kinds of files
- Upload files and large .txt files as attachments, beyond what fits in a request.

### 8. Users, workspaces, folders and nested chats
- Described in WORKSPACES.md, with a folder tree as in LM Studio. **Not to be started until the user says so.**

## Not tried yet

Work that is finished but was only tested against stand-ins:
- **The user tests the Forge plugin by hand and asked that its automatic tests are not run (26 Dec 2026).** They were last run before the Forge folder
  setting and the plugin monitor were added.
- A real Forge: `forgeui.*` blocks, "Generate and review", the sliders for steps and CFG.
- Commands of the Forge plugin in the command palette, and the cost of electricity against a real meter.
- Automatic compaction at 80% on the real model. Only "Make room" was tried there.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
