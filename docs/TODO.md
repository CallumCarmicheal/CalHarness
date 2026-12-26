# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 1. Compaction
- Old turns are replaced by a shorter version, and the user can see what is simplified and what is kept.
- Files have an id that stays the same since the seventh round. Older ones have none and need one first.
- The server knows how full the context is while a reply is written (`run.size` in agent.py), which can start it in time. LM Studio does not
  shorten anything itself for the API (see NOTES.md).
- The marks beside the chat should show where it was shortened. They are built from the stored messages, so they still reach the old ones.
- Attached text is not put through compaction. The model sees that it exists and asks for it when it wants to read it.

### 2. Library of a chat
- All attachments and images of a chat in one place, for the user and for the model.
- After compaction the model still sees a list, like:

      Resources:
        Attached text 123fefecqwdw - <one sentence about it>

- A tool lets the model read one of them by its id. The user will say more about this later.

### 3. More kinds of files
- Upload files and large .txt files as attachments, beyond what fits in a request.

### 4. Users, workspaces, folders and nested chats
- Described in WORKSPACES.md. **Not to be started until the user says so.**

## Not tried yet

Work that is finished but was only tested against stand-ins:
- A real Forge: `forgeui.*` blocks, "Generate and review", the sliders for steps and CFG.
- Commands of the Forge plugin in the command palette, and the cost of electricity against a real meter.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
