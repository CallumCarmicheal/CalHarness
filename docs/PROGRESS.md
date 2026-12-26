# Progress

- [x] Stage 1: server, database, streaming, basic UI
- [x] Stage 2: tree, versions, edit, stop, Continue. Tested against the fake LM Studio.
- [x] Real-model check (`scripts/check_lmstudio.py`): passed, see NOTES.md
- [x] Stage 3: context assembly and its panel, OpenUI rendering, forms, actions, local images. Tested against
  the fake and with the real model (see NOTES.md). Not tried on the real model: UI mode Always, the full prompt.
- [x] Stage 4: MCP servers, tool loop, approvals, tool cards, the Tools dialog, `list_images`, per-chat servers,
  on-demand tools, LM Studio token setting. Tested against `tests/fake_mcp.py` (stdio and HTTP) and with the
  real model. Not tried: the user's own MCP servers, an SSE server, `npx`, `start.sh`.
- [x] Stage 5: search, attachments, export and import, context meter, leaving out old turns, side panel. Images
  and text files also tried on the real model. Not tried there: a chat long enough to need cutting.
- [ ] Stage 6. Already done early: `start.bat`, `start.sh`, Host/Origin/CSP checks.
