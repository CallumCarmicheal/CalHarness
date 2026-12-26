# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 1. Faster tools, tool servers and MCP settings
Asked for on 26 Dec 2026, with two pictures of the Tools section. What takes long today: a server must first be unfolded to find
"Turn off", its tools are in a second fold, and there is only a list with "Ask" for each tool, one at a time.
- Turn a server on or off with a switch on its own line, without unfolding it.
- Turn each tool on or off with a switch, beside whether it asks first. Also all tools of a server at once: all on, all off, all "Ask".
- The same for "Use in every chat", and for the tools of the open chat, in the sidebar as well as in the settings.
- Search over the tools when there are many. Show at a glance which are off, which ask and which run by themselves.
- Adding, editing and importing a server should take fewer steps too.
- Keep the rules: a server's own "read-only" hint never allows a tool by itself, and secrets from `mcp.json` stay masked.

### 2. Command palette (Ctrl+P)
- Opens in place of the browser's print dialog. One search over all settings, chats and the text in them.
- Actions: new chat, switch model or theme, open the monitor, dock the settings, pause the queue, what the model sees,
  export, regenerate the title, stop, continue.
- **An API for plugins to add their own commands**, for example Forge with "Generate an image from this text".
  A command from a plugin follows the same rules as its buttons: it runs only when the user picks it.

## Later

### 3. Compaction
- Old turns are replaced by a shorter version, and the user can see what is simplified and what is kept.
- Files have an id that stays the same since the seventh round. Older ones have none and need one first.
- Attached text is not put through compaction. The model sees that it exists and asks for it when it wants to read it.

### 4. Library of a chat
- All attachments and images of a chat in one place, for the user and for the model.
- After compaction the model still sees a list, like:

      Resources:
        Attached text 123fefecqwdw - <one sentence about it>

- A tool lets the model read one of them by its id. The user will say more about this later.

### 5. More kinds of files
- Upload files and large .txt files as attachments, beyond what fits in a request.

### 6. Users, workspaces, folders and nested chats
- Described in WORKSPACES.md. **Not to be started until the user says so.**

## Not tried yet

Work that is finished but was only tested against stand-ins:
- A real Forge: `forgeui.*` blocks, "Generate and review", the sliders for steps and CFG.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.
