# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 7. Users (needs answers first)
Workspaces, their folders and the tools for files and commands are built (27 Dec 2026, see ARCHITECTURE.md). What is left are users and signing in.
WORKSPACES.md has the questions for the user under "Questions for the user". Without a second person it brings nothing, so it waits for those answers.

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
