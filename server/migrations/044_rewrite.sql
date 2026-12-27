-- A fork that is being rewritten: how far it is, and every text of it with what it becomes. See rewriting.py.
ALTER TABLE chats ADD COLUMN rewrite TEXT;
CREATE TABLE rewrite_items (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    n INTEGER NOT NULL,
    message_id TEXT NOT NULL, -- Empty for the title.
    part TEXT NOT NULL,
    who TEXT NOT NULL,
    old TEXT NOT NULL,
    new TEXT,
    state TEXT NOT NULL DEFAULT '', -- '' not looked at yet, touched, same, changed, failed
    note TEXT NOT NULL DEFAULT '',
    hint TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (chat_id, n)
);
