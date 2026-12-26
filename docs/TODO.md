# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 1b. Slash commands, questions on the side and temporary chats
Asked for on 26 Dec 2026, next in line.
- **Commands** typed in the message box: `/compact`, `/fork` (branch into a new chat), `/aside`, `/new`, `/temporary`, `/rename <title>`, `/export`, `/model`,
  `/pin`, `/tools`, `/help`. They use the same list as the command palette, so a plugin adds to both at once.
- **Pleasant to type**: a list opens at `/` and gets shorter with each letter, each command says what it does, Tab or Enter completes, the command stands in the
  box as a coloured chip, and a hint shows what it expects next. Also for commands of plugins. A `/` in the middle of a text, or a path, is only text.
- **`/aside`** (also `/btw`, the user's first name for it): a small chat at the right that knows the open chat as it was when asked. For throwaway questions:
  nothing of it is saved, and nothing goes into the chat. It should reuse LM Studio's cache, as the start of the request is the same.
- **Temporary chats** that are not saved. Kept in memory and gone when CalHarness closes; only what needs a real file goes to a folder in `%TEMP%`, which is
  emptied at start and end. No title, recap or search entry, and a sign that shows the chat is temporary. "Keep this chat" turns it into a normal one.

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
- **Folders**: virtual paths with folders in them, not one large messy root. A path is only a name in the database, so moving is cheap and safe.
- **Commands** (26 Dec 2026): `library_list`, `library_search`, `library_view_item`, `library_view_image`, `library_write_item`, `library_move_item`,
  `library_create_dir`, `library_delete_item`, `library_delete_folder`, `library_restore`.
- **Deleting asks the user first**, by default, for an item and for a folder. "Always allow" is not offered for a folder. (Suggestion.)
- **Deleting only marks.** What is marked is gone for the model, unless it sets a flag on list or search that shows marked items. The user sees it under
  "Deleted" and can bring it back, also all of it at once, so that a rogue agent can wipe nothing. Overwriting keeps the version before it, for the same reason.
  When marked items are really removed is the user's choice, never the model's.
- The setting "Delete files that nothing uses any more" (now for attachments and images) goes over to the Library.
- To decide: whether an item belongs to a chat or to the whole workspace. Suggestion: made in a chat, readable in the workspace, and never beyond it.
- **Stored as files, not in the database**: one file per version under `data/library/`, with a long id as its name. The database only has the name, kind,
  size and sentence.
- **Compressed once, one file at a time** (asked for on 26 Dec 2026). A file is written once and then only read or deleted; a change makes a new file. So the
  SSD sees one small write per version, and never a large archive written again. Suggestion: zstd (in Python since 3.14) or gzip rather than 7z, as they read
  back at once and need no other program. Images are left as they are, for they are compressed already. NTFS compression is then not needed.
  Text that the model writes in pieces is saved when it is finished, not with every piece.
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

### 4b. Asking for a folder outside the list
- Asked for on 26 Dec 2026. Now `list_images` in another folder is approved and then fails with "That folder is not allowed".
- The approval prompt says that the folder is not on the list and offers: only this time, for this chat, always (adds it to the list), or deny.
- **A general API**: a tool or plugin gives, for these arguments, what it needs to know, as controls in the prompt (choices, switches, a text), and gets the
  answers with the call. The model never sees the controls and cannot fill them in.
- The paths are checked before the call runs, for `view_images` and `list_images` alike. Inside the allowed folders nothing changes. For one outside, the
  user is asked to accept or deny.
- **Time limit**, one mechanism for everything that waits for the user (approvals, folders, `ask_user`). The general default is "wait until answered", and
  each tool can have its own limit in its settings. Shipped with 30 seconds for `view_images` and waiting for all others. When the time is over the call
  ends, access stays denied, and the model is told that the user did not respond in that time.
  The prompt shows the seconds that are left. The server counts, so a closed tab does not stop it.
- An answer that comes too late never changes what the call was allowed. For `ask_user` it can still be sent, as a normal message.
- When it asks: first said "only when the tool asks each time", then for `view_images` whenever the path is outside the list. So "always allow" still asks
  for such a path, and "deny" refuses without asking.
- The server checks the folder again when the call runs, with links and short names resolved, against exactly what was allowed.
- Seen in the user's picture: "Always allow" stands below the bar with the buttons, where it looks like it does not belong to them.

### 4c. The model asks the user, and calls for attention
- Asked for on 26 Dec 2026. A tool `ask_user`: a question with a free text, one choice or several, and "Other" with a box. The reply waits, and goes on with
  the answer. It uses the same controls as 4b. The user can also decline. A flag turns the tool on or off, in general and for a chat.
- **Attention**: a notification of the browser and a sound, for a question and for an approval that waits. Each has a switch. A click opens the chat.
- **Only one tab does it.** The open tabs agree on one with the Web Locks API, and none does when the chat is in view and has the focus.
- The browser asks for permission, so that is only requested when the user turns notifications on. Sound needs one click in the page before it can play.
- A question from a chat in the background also shows in the chat list, as approvals do.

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
- Automatic compaction at 80% on the real model. Only the "Compact" button was tried there.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
