CREATE TABLE chats (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL DEFAULT 'New chat',
    title_auto     INTEGER NOT NULL DEFAULT 1,
    system_prompt  TEXT,              -- NULL means: use the global default
    model          TEXT,              -- NULL means: use the global default
    ui_mode        TEXT,              -- NULL means: use the global default
    sampling       TEXT NOT NULL DEFAULT '{}',
    pinned         INTEGER NOT NULL DEFAULT 0,
    active_leaf_id TEXT,
    created_at     INTEGER NOT NULL,
    updated_at     INTEGER NOT NULL
);

CREATE TABLE messages (
    seq               INTEGER PRIMARY KEY AUTOINCREMENT,  -- sibling order
    id                TEXT NOT NULL UNIQUE,
    chat_id           TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    -- Deferred rather than cascading: SQLite caps cascade depth, and chats can be deeper.
    parent_id         TEXT REFERENCES messages(id) DEFERRABLE INITIALLY DEFERRED,
    role              TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    parts             TEXT NOT NULL DEFAULT '[]',
    model             TEXT,
    status            TEXT NOT NULL DEFAULT 'done',
    error             TEXT,
    usage             TEXT,
    form_state        TEXT,
    undo              TEXT,           -- the reply as it was before the last Continue
    selected_child_id TEXT,           -- the branch last viewed below this message
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL
);
CREATE INDEX messages_chat ON messages(chat_id);
CREATE INDEX messages_parent ON messages(parent_id);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE tool_permissions (
    server TEXT NOT NULL,
    tool   TEXT NOT NULL,
    policy TEXT NOT NULL CHECK (policy IN ('ask', 'allow', 'deny')),
    PRIMARY KEY (server, tool)
);
