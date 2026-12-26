-- How to take back what the model changed in files: only the lines that were replaced, compressed. See undo.py.
CREATE TABLE file_changes (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id     TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    message_id  TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    call_id     TEXT NOT NULL,
    path        TEXT NOT NULL,              -- where the file is after the change
    shown       TEXT NOT NULL,
    came_from   TEXT NOT NULL DEFAULT '',   -- where it was, if it was moved
    before_mark TEXT NOT NULL,              -- hashes, empty for no file
    after_mark  TEXT NOT NULL,
    change      BLOB,                       -- NULL where the file did not exist
    size        INTEGER NOT NULL,
    undone      INTEGER NOT NULL DEFAULT 0  -- then `change` leads the other way
);
CREATE INDEX file_changes_chat ON file_changes(chat_id);
CREATE INDEX file_changes_message ON file_changes(message_id);
-- What the project of a chat says to the model (AGENTS.md), as it was when the chat began. Read again only when asked, or the model would have to read the whole chat again.
CREATE TABLE project_notes (
    chat_id TEXT PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
    path    TEXT NOT NULL,
    shown   TEXT NOT NULL,
    mark    TEXT NOT NULL,
    text    TEXT NOT NULL,
    below   TEXT NOT NULL DEFAULT ''        -- the message with the notes of the last compaction, when it was read
);
