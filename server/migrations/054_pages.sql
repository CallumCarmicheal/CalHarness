-- What a user changed on a page of a plugin, see server/pages.py. It goes with the chat or the workspace.
CREATE TABLE chat_pages (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    plugin  TEXT NOT NULL,
    page    TEXT NOT NULL,
    state   TEXT NOT NULL,             -- JSON, in the shape of messages.form_state for one block
    PRIMARY KEY (chat_id, plugin, page)
);
CREATE TABLE workspace_pages (
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    plugin       TEXT NOT NULL,
    page         TEXT NOT NULL,
    state        TEXT NOT NULL,
    PRIMARY KEY (workspace_id, plugin, page)
);
