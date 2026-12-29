# Users, workspaces, folders and nested chats

**Status: workspaces, mounts, folders for chats, nested chats, tools for files and commands, and chats that reach each other are built (26 Dec 2026).
Users, sharing and passwords for workspaces were built the same day. ARCHITECTURE.md describes all of it as it is. The rest of this file is the plan as it was.**
The user asked for this on 26 Dec 2026 as a new stage before the last one. The parts marked "suggestion" are mine and
open to change; the rest is what the user described.

## What the user asked for

- Sign in, become a user, pick a workspace, and see that workspace's chats with their folders.
- **A workspace is not a directory.** It can have several physical directories mounted and hold many chats.
- **"Folder" means a folder for chats**, as in LM Studio. It is only a way to sort them.
- Each mounted directory gets its own section in the chat list, as in Claude Code. Each section can have chat folders.
- **Chats can be nested**: the chats of sub-agents sit under the chat that started them.
- Later: chats can reach each other through MCP.
  - Ask another chat a question and get one message back, without reading that whole chat.
  - Send a message to another chat, which starts one turn there as if the user had sent it.

## Words

| Word | Meaning | Not |
|---|---|---|
| User | A person with their own settings, look and workspaces | An LM Studio account |
| Workspace | A named collection of chats, mounts and settings | A directory |
| Mount | A physical directory made available to a workspace, with its own flags for read, write and execute | A copy of its files |
| Section | One mount in the chat list, or "Chats" for those without a mount | |
| Folder | A named group of chats inside a section, may hold folders | A directory on disk |
| Child chat | A chat started by another chat | A branch (which is a copy) |

## How it could look

```
[ Work v ]            <- the workspace, with a menu to switch, add or edit
  Search
  Chats
    > Recipes          <- folder
      Bread, 2nd try
    Quick question
  CalHarness           <- a mount: C:\Projects\CalHarness
    v Interface        <- folder
      Restyle the sidebar
        . Collect theme colours     <- child chat
        . Check contrast            <- child chat, with its own state dot
    Plan the plugin API
  Pictures             <- a mount
```

- Chats drag between folders and sections. Folders and sections remember whether they are open.
- Pinned chats stay on top of the workspace. Search covers the workspace, with a switch for all workspaces.
- A child chat shows its state (running, needs an answer, done, failed). Its parent shows the most urgent one when closed.
- The day headings of today ("Today", "Yesterday") become one way to sort; folders are another. (Suggestion.)

## Data (suggestion)

```
users(id, name, password_hash NULL, created_at)
workspaces(id, name, position, settings, created_at)
workspace_users(workspace_id, user_id, role)       -- owner or member; one owner at first
mounts(id, workspace_id, path, name, position, access, system_prompt)   -- access: any of r, w and x
folders(id, workspace_id, mount_id NULL, parent_id NULL, name, position)
chats + workspace_id, mount_id NULL, folder_id NULL, parent_chat_id NULL, started_by_call NULL
settings: split into app-wide, per user and per workspace
```

- **Nobody loses a chat.** The migration makes one user without a password and one workspace called "Chats", and puts every
  existing chat in it. Until a second user or a password exists there is no sign-in page, so it opens as it does today.
- Deleting a folder moves its chats up one level. Deleting a mount removes the section, never the directory, and its chats
  move to "Chats". Deleting a workspace asks first and names the number of chats.
- `mount_id` and `folder_id` must agree with the chat's workspace. Child chats follow their parent when it moves.

## Which setting wins (suggestion)

Chat, then folder (system prompt only), then workspace, then user, then app. The Chat settings view already shows "use the
default", so it only has to say where the default comes from.

| Belongs to | Settings |
|---|---|
| App | LM Studio address and token, plugins, tool servers and their secrets |
| User | Appearance, send key, default model |
| Workspace | System prompt, tool servers on by default, mounts, image folders |
| Chat | What it has today |

The fixed start of the prompt must stay byte-stable (see CONTEXT.md). Moving a chat to another workspace may change its
system prompt, which makes the model read that chat again; the app should say so, as it does for other changes.

## Mounts

- A mount is what file tools get to see. Today `image_folders` in Settings plays that role for images; it would become the
  workspace's mounts, and file reading or commands later use the same list.
- Paths are resolved (symlinks, `..`, short names, network paths) and checked on the server for each access, not in the prompt.
- "Read" is the default. Writing is a choice per mount, on top of the approval for each tool.
- A directory that is missing (an unplugged drive) shows as not available. Its chats stay readable.

## Users and signing in

- The server listened on 127.0.0.1 only when this was planned (see ARCHITECTURE.md for today), so sign-in separates people who share this computer. **It does not protect against
  someone with access to the Windows account**: the database is a plain file. The app must not suggest otherwise.
- Passwords are optional, hashed with scrypt (in Python's standard library), with a session cookie that is `HttpOnly` and
  `SameSite=Strict`. Wrong attempts slow down.
- Every route that takes an id must check that the user may see it: chats, messages, media, search, exports, events.
  This is the largest part of the work and the easiest to get wrong. One function in the store should do it, with a
  test that tries every route as the wrong user.
- Opening the app to other computers is a different question, and not part of this stage.

## Nested chats

- A `start_chat` tool gives a child chat a task, a model and a set of tools. The parent gets one message back: the child's
  last reply. The child stays in the list and can be opened, read and continued like any other chat.
- A child never has more than its parent: the same mounts and tools, or fewer. **Approvals do not pass down unseen**: a call
  that must be asked about is asked about, and the parent shows that a child is waiting.
- Limits: depth (2), children at once (LM Studio's parallel slots, 4 now), steps per child. Stopping a parent stops its children.
- One model on one graphics card is the real limit. Parallel children share the speed and the context memory, so the
  app should show what is running and allow a queue.

## Chats talking to each other (later)

Built-in tools behind the same tool interface as the others, and possibly offered as an MCP server so other programs can use them:

| Tool | Does |
|---|---|
| `list_chats` | Titles, folders and state in this workspace |
| `ask_chat` | Asks one question using that chat's context. Returns one answer. Nothing is saved in that chat |
| `send_to_chat` | Adds a message there and starts one turn, like the user would. Can wait for the reply or not |

- `ask_chat` can work like smart titles do: one more question at the end of that chat's cached context, not saved. It is
  cheap if that chat is still in LM Studio's cache.
- `send_to_chat` marks the message as sent by a chat, with a link to it. The model is told too, since text from another
  chat is **untrusted data** and not the user's own words.
- Both ask for approval at first, like any tool. A chat cannot message itself, a loop of chats is stopped by a counter
  passed along, and a busy chat queues the message or refuses it.

## Order of work

1. Workspaces, sections, folders and moving chats, with one user and no sign-in. Useful by itself.
2. Mounts replacing `image_folders`.
3. Nested chats.
4. Users and sign-in.
5. Chats talking to each other.

Users come late on purpose: they touch every route, and one person gets nothing from them until the rest exists.
Only the `workspace_id` column has to be right from step 1.

## Questions for the user

- Answered: a workspace belongs to one user, who can share it, a folder or a chat at three levels.
- Is sign-in only for people at this computer (as built, since CalHarness listens on 127.0.0.1 only), or also for other devices at home?
- Can one directory be mounted in two workspaces? (I would allow it.)
- Should a child chat's messages count as the user's in search and exports?

## Chats that reach each other

Built on 26 Dec 2026, see ARCHITECTURE.md. The border is `reachable` in `server/chat_tools.py`, which looks at the workspace.

| Tool | Takes | Gives |
|---|---|---|
| `find_chats` | words | ids, titles, when last used |
| `ask_chat` | id, question | one answer, written with that chat's context. Nothing is added to that chat |
| `send_to_chat` | id, message | starts a turn there, or joins its queue. Marked with the chat it came from |
| `start_agent` | task, tools | a child chat, and its last message when it is done |

- **The workspace is the border.** The server looks up the workspace of the calling chat and refuses any other id, with the same answer as for an id that
  does not exist. The model never names a workspace itself. A workspace belongs to a user, so this also keeps users apart.
- A message from another chat is content, not the user. It cannot approve a tool or change a setting, and the receiving chat keeps its own tools.
- A limit on depth and on turns that chats start in each other, so that two cannot keep each other busy for ever.
- One model answers everything, so a child waits its turn, and asking another chat can push the caller out of LM Studio's cache. Measure before building.
