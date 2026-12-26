# Build plan

The full original brief is in BRIEF.md. What is still to come is in TODO.md.

The stages come from the original brief. Test and commit each stage before the next.

1. Server, database, streaming chat with the fake LM Studio, basic UI
2. Message tree: edit, regenerate, version arrows, stop, Continue
   - **STOP here** and ask the user to run `scripts/check_lmstudio.py`.
3. **Context assembly first** (see CONTEXT.md), then OpenUI rendering, compact + full prompts, actions and forms, telemetry off,
   **local images in OpenUI** (serving side)
4. Tool providers, MCP host, tool loop, approvals, settings page,
   **built-in `list_images` tool** (so the model can discover local files)
5. Search (FTS5), attachments (images by button/paste/drop, text files),
   export/import, context meter, side panel
6. **Users, workspaces, folders and nested chats** (WORKSPACES.md). Starts without asking once the items before it in TODO.md are done;
   until then the work is refining the interface.
7. Polish, security tests, `start.bat`/`start.sh`, README

## Added by the user after the brief (25 Dec 2026)

- **Extensible code base.** Proper harness features (file reading, running commands)
  may come later. Tools go through one provider interface (see ARCHITECTURE.md).
- **Images in chat** as attachments (already stage 5).
- **Images from the local disk inside OpenUI.** Target request: "show me a carousel of
  images from my Pictures folder".
- **Project knowledge lives in `docs/`** so nothing is lost across context compaction.
- pnpm for all Node packages.

## Not in version 1

Cloud sync, embeddings search, voice, built-in shell and
general file tools, MCP Apps (`ui://`). Leave room for them; MCP Apps is likeliest next.

## Done means

- Double-clicking `start.bat` on a clean Windows machine with Python gives a working chat.
- "A table comparing three laptops with right-aligned prices, then a carousel" renders live.
- "Show me a carousel of images from my Pictures folder" works, after folder permission.
- Edit, regenerate, versions and continue all survive a restart.
- A pasted `mcpServers` config works and asks before each tool runs.
- Tests pass. README covers setup, settings, data location, backup, troubleshooting.
- The final message says what was only tested against fakes, and anything incomplete.
