-- What a chat still lacks: a title, a recap with follow-ups, summaries, or all of them for the whole chat. A row goes when its work is done,
-- so what was cut off by a new message or by closing CalHarness is known and made later. See server/background.py.
CREATE TABLE chat_work (
    message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,                  -- title, suggest, summaries, all, redo, or redo:<number of the part>
    chat_id    TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    later      INTEGER NOT NULL DEFAULT 0,     -- The user stopped it, so it goes to the end of the line.
    tries      INTEGER NOT NULL DEFAULT 0,
    error      TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    PRIMARY KEY (message_id, kind)
);
CREATE INDEX chat_work_of ON chat_work(chat_id);
