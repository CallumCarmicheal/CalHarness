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

- [x] Dragging a chat keeps it in its mount. The right-click menu moves it to another mount or unmounts it.
- [x] A slider above the chats: sorted by folders, or one list by last use (today, this week, this month, earlier).

C. Auto-approve
- [x] Looked up how others do it (Claude Code, Codex, Strata, nib, ringmaster, dsh): see AUTO-APPROVE.md.
- [x] TypeSafe's Jev and other servers with the same "System One" API decide, if one is set in the settings. **Only tried against a stand-in.**
- [x] Without one, the chat's model is asked in a request of its own.

D. Users
- [ ] Users, each with workspaces of their own.
- [ ] Share a workspace, a folder or a single chat with another user.
- [ ] Three levels: read only; read and interact (use the chats that are there, not make new ones); full access.
- [ ] A password for a workspace. Nothing is encrypted: it is a check before it opens.

E. - [ ] The list of key features of an agent harness, below under "Features of an agent harness".

### 8. A patch tool, and no writing over changes the model has not seen (asked for on 26 Dec 2026)
Today `edit` finds one text and replaces it, and `write` replaces a whole file. The user wants something like `files_apply_patch`, which is nicer for the model, and
a guard so that it does not write from what it remembers after a file changed.

What is there: a file that changes between the question to the user and the write is noticed (`_mark` and `keep.seen` in `files.py`).
**What is missing:** nothing notices a file that changed after the model *read* it. `edit` only fails if its text is gone, and `write` simply replaces everything.
- [ ] First look at how others do it safely: the patch format of Codex (`apply_patch`, with context lines instead of line numbers), Claude Code (a file must have been read, and
      is refused when it changed since), Aider (search and replace blocks, unified diffs, what it does when a block does not fit), OpenCode, Cline, Strata. Write down what each does about: several
      files in one patch, a hunk that does not fit, loose matching of spaces, line ends and encodings, creating, renaming and deleting files.
- [ ] Remember per chat the mark of each file as the model last saw it (read, search, its own write). A `write` or patch of a file that is different now, or was never read, is refused, and the answer
      says what changed so that the model can go on without reading all of it again.
- [ ] What counts after the chat was compacted, branched, edited or handed to an agent: only what is still in the model's context counts as seen.
- [ ] `apply_patch`: all or nothing over all files, checked in memory first, shown as one change per file, written through a temporary file, with the same limits as `edit` (mounts, flags, careful files).
- [ ] Measure on the real model which form it gets right most often before `edit` is replaced or kept beside it.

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
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
