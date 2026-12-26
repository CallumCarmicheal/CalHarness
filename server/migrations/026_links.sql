-- Addresses that show a chat or a file of the Library to someone who may not open the original.
CREATE TABLE links (
    token      TEXT PRIMARY KEY,   -- in the address, which its owner can always copy again
    kind       TEXT NOT NULL CHECK (kind IN ('chat', 'file')),
    target     TEXT NOT NULL,
    user_id    TEXT NOT NULL,      -- who made it
    access     TEXT NOT NULL CHECK (access IN ('open', 'login', 'password')),
    password   TEXT,               -- bcrypt
    options    TEXT NOT NULL,      -- what of a chat is shown
    data       TEXT,               -- the chat as it was then, with nothing in it that is not shown. A file is always as it is now
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    expires_at INTEGER
);
CREATE INDEX links_target ON links(kind, target);
