-- Commands that go on in the background. `state`: running, ended, late (its time was up), stopped, or interrupted (CalHarness closed). `told`: the chat has the result.
CREATE TABLE commands (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    message_id TEXT NOT NULL,
    command TEXT NOT NULL,
    folder TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'running',
    code INTEGER,
    output TEXT NOT NULL DEFAULT '',
    hops INTEGER NOT NULL DEFAULT 0,
    told INTEGER NOT NULL DEFAULT 0,
    started_at INTEGER NOT NULL,
    ended_at INTEGER
);
CREATE INDEX commands_of_chat ON commands(chat_id, told);
