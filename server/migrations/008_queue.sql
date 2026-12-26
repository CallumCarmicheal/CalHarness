-- Messages that wait until the reply before them is done. The server sends them, also with no page open.
CREATE TABLE queue (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    attachments TEXT NOT NULL DEFAULT '[]',
    created_at INTEGER NOT NULL
);
CREATE INDEX queue_of_chat ON queue(chat_id, position);
-- Why the queue of a chat waits: empty (it does not), user, stopped, error or restart.
ALTER TABLE chats ADD COLUMN queue_paused TEXT NOT NULL DEFAULT '';
