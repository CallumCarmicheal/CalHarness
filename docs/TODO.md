# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 7. Mounts, permissions, auto-approve, users (asked for on 26 Dec 2026)
In this order. A box is ticked when it is built and tested.

**Words.** *Folders* sort chats in the list. *Mounts* are real folders of the computer. A mount belongs to a workspace, a workspace to a user.

A. Mounts and what the model may do
- [x] The names Folders and Mounts everywhere: page, tools, messages, docs.
- [x] Read, write and execute are three flags of their own, no longer steps that include each other.
- [x] A mount has default flags. A new chat in it starts with them. Other chats start with none and ask, also for folders that are no mounts.
- [x] Each chat has its own flags, changed in the chat box.
- [x] On the right side, each chat can override the built-in tools, the MCP servers and every single tool of them.

B. How mounts and folders look and behave
- [x] Mounts look clearly different from folders, so that it is easy to see which directory they stand for.
- [x] Right-click a mount: open in the file explorer, copy the path, and so on.
- [x] Hovering shows the path and the number of chats. The same for folders.
- [x] A browser to choose the directory of a mount: a list of the folders inside, opened step by step.

- [x] Chats and folders are dragged anywhere, also into a mount and out of it (at first only within one; changed at the user's wish).
- [x] A slider above the chats: sorted by folders, or one list by last use (today, this week, this month, earlier).

C. Auto-approve
- [x] Looked up how others do it (Claude Code, Codex, Strata, nib, ringmaster, dsh): see AUTO-APPROVE.md.
- [x] TypeSafe's Jev and other servers with the same "System One" API decide, if one is set in the settings. **Only tried against a stand-in.**
- [x] Without one, the chat's model is asked in a request of its own.

D. Users
- [x] Users, each with workspaces of their own.
- [x] Share a workspace, a folder or a single chat with another user.
- [x] Three levels: read only; read and interact (use the chats that are there, not make new ones); full access.
- [x] A password for a workspace. Nothing is encrypted: it is a check before it opens.
- [ ] Left for later: a Library for each user (now it belongs to the first one), the name of the writer beside a message in a shared chat.

E. - [x] The list of key features of an agent harness, below under "Features of an agent harness".

### 8. A patch tool, and no writing over changes the model has not seen (built on 26 Dec 2026)
How it works is in ARCHITECTURE.md, "Changing files".
- [x] The guard, the patch tool, undo (off by default) and project instructions.
- [ ] Measure on the real model which form it gets right most often: `patch`, `edit` or `write`. Until then all three are there.
- [ ] Read Aider's, OpenCode's and Codex's own code for what they do when a hunk does not fit. Only their descriptions were read.
- [ ] `AGENTS.md` in folders below the top of a mount.

### 8b. Import as a dialog of its own (asked for on 26 Dec 2026)
The icon is done: it no longer looks like the one for export.
- [ ] A wide dialog that goes step by step: where the chat comes from (LM Studio, or a file exported here), choosing the file (also by dropping it), what comes along, done.
- [ ] LM Studio: offer its conversations to choose from, not only a file. Its folder is only read when the user asks for that.
- [ ] A chat exported as **Markdown** can be imported too. Today only JSON can. Thoughts, tool calls and other versions are not all in the Markdown, so the dialog says what is missing.
- [ ] The choosing of messages, thoughts and tool calls is the one that is there for LM Studio (`Picker` in `ImportDialog.tsx`), for every source.

### 8c. Memories (asked for on 26 Dec 2026)
A mix of how ChatGPT and Claude remember. ChatGPT shows only a summary and hides the entries; here **both** are shown.
- [ ] Four tiers: **chat, folder, mount and workspace**. A chat is given its own memories and those of every tier it is in.
- [ ] **Optional.** On, off or "as above" for each chat, folder, mount and workspace. What is not set follows its parent: the chat its folder, a folder the one it is in, the top
      folder its mount (or the workspace when it is in none), the mount its workspace. The settings say which level decided.
- [ ] A tool with which the model adds, changes, searches and forgets memories, and a page where the user does the same.
- [ ] After every new or changed memory, one pass over all memories of that tier writes its summary anew. Several changes in a row are one pass, and it gives way
      to chats the way the summaries of the Library do (`describing.py`: idle, stopped at once, goes on later).
- [ ] **They expire**: a memory that was not used or changed for a month goes to an archive and is no longer given to the model or counted in the summary. Nothing is
      deleted; the user brings it back by hand. To decide: what counts as used (the model says which memory it used, or a search found it).
- [ ] Tie it to the Library and to messages between chats: a memory can point to an item or a chat it came from, and the search across chats finds memories too.
- [ ] Mind the prompt cache: a changed summary at the top of the prompt makes the model read the whole chat again, so it should reach a chat that is going on only at a good moment
      (a new chat, after compaction) or at its end.
- [ ] With users: whose memories a shared chat, folder or workspace gives, and who may see them. Temporary chats read none and write none, unless the user says so.

### 8d. A model for each system (asked for on 26 Dec 2026)
- [ ] One place in the settings that lists what uses a model by itself, each with "Same as the chat" or one of its own: titles, recaps and suggestions, summaries of thoughts
      (has one: `summary_model`), compaction, the judge of auto-approve, summaries of the Library, the text of a Knowledge Base, memories.
- [ ] Say what it costs: a second model needs its own VRAM, and LM Studio may load it when it is asked for. Summaries of the Library never load one.

### 8e. Another pass on the settings (asked for on 26 Dec 2026, after 8c and 8d)

### 9. A tool that runs JavaScript in a sandbox (asked for on 26 Dec 2026, the next large tool feature)
The whole request is in [JAVASCRIPT-TOOL.md](JAVASCRIPT-TOOL.md). In short: `run_javascript` for sums, statistics, JSON, text and algorithms. QuickJS-NG in
WebAssembly, run by Wasmtime from Python in a worker process that CalHarness starts and stops itself. No browser, Node or Docker, and it works
while no page is open.
- [ ] Look at what QuickJS-RS and wasmtime-py offer today on Windows, and at the prototype (`quickjs-wasmtime-feasibility.zip`, not in this repo yet: ask the user for it).
- [ ] The engine: fuel, epoch deadline with a real ticker, memory limits of its own, a fresh store for each call, the module compiled once. Pinned versions; a patch, if one is needed, kept in the repo and checked before it is applied.
- [ ] The worker: started when first needed, almost no environment, a bounded protocol of plain data, deadlines, cancelling, restarted after a crash. What the system really enforces on Windows and on Linux is found out and said openly.
- [ ] The tool: allowed without asking (like other tools that change nothing), except where the user chose otherwise, and off when the sandbox cannot start. Never another way to run the code.
- [ ] Output with one budget for prints, result and errors; BigInt, NaN and circular values without silent loss; errors the model can use.
- [ ] Runs and calls per turn limited, so that trying again is no way around the limits.
- [ ] The page: code, output, result, time and fuel in the tool card; the settings with fixed upper bounds.
- [ ] Tests of section 16 of the request (function, isolation, limits, queue without a page), benchmarks, and a document on how it works, its limits and what risk is left.

### 10. Other programs than LM Studio (stretch goal, the last part)
Asked for on 26 Dec 2026, not needed soon.
- Any address that speaks the OpenAI API: `/v1/chat/completions`.
- **Strata.** It serves the OpenAI API at `/v1`, by default on `127.0.0.1:8080`. Whether it has more than that is not known yet.
- **LM Studio stays the main one.** What only it can do becomes optional and is hidden for a program that cannot do it, instead of failing: which models
  are loaded and their context length, loading and unloading, how far the prompt was read, statistics of a reply, its server log in the monitor, taking
  over its tool servers and chats. Where the context length is not told, the user types it in, because compaction and the meter depend on it.
- How: one small class per program with a list of what it can do. The rest of the app asks that list and never the name of the program.

## Features of an agent harness

What programs of this kind usually have, and how far this one is. **Bold** is what I would build first, because the parts it needs are there. My order, not asked for.

| Feature | Here |
|---|---|
| Tools for files, search and commands, with a difference shown first | There |
| MCP servers, approvals per tool, per chat and per mount, auto-approve | There |
| Plan of steps, questions to the user, sub-agents, chats that reach each other | There |
| Compaction, pins, message queue, branches, "What the model sees" | There |
| Skills | Partly: a Knowledge Base takes SKILL.md files. No scripts, and none that come with a project |
| **Patch tool and a guard against stale writes** | Built, see ARCHITECTURE.md "Changing files" |
| **Undo of file changes** | Built, off by default. Only for the app's own file tools: what a command changes is not covered |
| **Project instructions** (`AGENTS.md` or `CLAUDE.md` of the mount) | Built. Only at the top of a mount |
| **Plan first**: a mode in which nothing can be changed until the user accepts a plan | Missing. The flags of a chat can already be set to read only by hand |
| **Commands in the background**: start, look at the output, stop | Missing. A command holds the turn until it ends or its time is up |
| Sandbox for commands | Missing. A command can do what the user can. On Windows: a restricted account, a container or WSL. This also decides how far auto-approve can go |
| JavaScript in a sandbox | Section 9 |
| Web search and fetching pages | Only through an MCP server. Of its own it needs a guard against addresses in the home network |
| Memory across chats | Planned (8c). Partly: the Library and the Knowledge Base, when the user or model writes there. Nothing is kept by itself |
| Git: changes of a chat, commit, worktree for each agent | Only through commands |
| Agents side by side, each with a model of its own | One after another. One graphics card answers one at a time |
| Hooks: a program of the user before or after a tool call | Missing. The plugin interface is the place for it |
| Scheduled tasks and goals that go on by themselves | Missing. Needs limits first: turns, time and electricity |
| Limits for a task: steps, time, cost | Partly: steps and time per tool, the cost of electricity is shown |
| Errors of linters and language servers after an edit | Missing |
| Trying again and measuring: a set of recorded tasks and tool calls, to compare models, prompts and the judge of auto-approve | Missing. A few hundred judged calls would show how good auto-approve is |
| A log of what tools did, across chats | Partly: in each chat and the monitor |
| Use from other devices | Missing on purpose: it listens on 127.0.0.1 only. Needs HTTPS and a password for every user |

## Not tried yet

Work that is finished but was only tested against stand-ins:
- **The user tests the Forge plugin by hand and asked that its automatic tests are not run (26 Dec 2026).** They were last run before the Forge folder
  setting and the plugin monitor were added.
- A real Forge: `forgeui.*` blocks, "Generate and review", the sliders for steps and CFG.
- Commands of the Forge plugin in the command palette, and the cost of electricity against a real meter.
- Automatic compaction at 80% on the real model. Only the "Compact" button was tried there.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The Library and the plan were tried on the real model once each (26 Dec 2026), without images and without a long text.
- Summaries of the Library's files on the real model: how good they are, whether it goes on well after a stop, and how soon LM Studio stops. The text for a Knowledge Base too.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
