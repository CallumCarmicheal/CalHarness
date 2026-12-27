-- What is remembered in one chat (server/memories.py). `made_call` and `last_call` name the tool calls that wrote it, empty for the user.
CREATE TABLE memories (
    chat_id    TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    number     INTEGER NOT NULL,
    text       TEXT NOT NULL,
    by         TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    made_call  TEXT NOT NULL,
    last_call  TEXT NOT NULL,
    forgotten  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, number)
);
