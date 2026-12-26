-- People who share this computer. There is one until the first one adds another, and nobody signs in before that or before a password is set.
CREATE TABLE users (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password   TEXT,                         -- scrypt, NULL means none
    admin      INTEGER NOT NULL DEFAULT 0,   -- settings of the app, tool servers, plugins, the Library, the monitor, other users
    computer   INTEGER NOT NULL DEFAULT 0,   -- files and programs of this computer, and tool servers
    appearance TEXT,                         -- NULL means: as in the general settings
    created_at INTEGER NOT NULL
);
INSERT INTO users(id, name, admin, computer, created_at) VALUES ('first', 'Me', 1, 1, CAST(strftime('%s', 'now') AS INTEGER) * 1000);
CREATE TABLE sessions (
    key        TEXT PRIMARY KEY,             -- the hash of what the cookie holds
    user_id    TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
-- What a user lets another one see or do.
CREATE TABLE shares (
    kind    TEXT NOT NULL CHECK (kind IN ('workspace', 'folder', 'chat')),
    target  TEXT NOT NULL,
    user_id TEXT NOT NULL,
    level   TEXT NOT NULL CHECK (level IN ('read', 'interact', 'full')),
    PRIMARY KEY (kind, target, user_id)
);
ALTER TABLE workspaces ADD COLUMN user_id TEXT NOT NULL DEFAULT 'first';
ALTER TABLE workspaces ADD COLUMN password TEXT;
-- Who made a chat, if it was not the owner of its workspace. One that is not saved is only for that user.
ALTER TABLE chats ADD COLUMN made_by TEXT;
ALTER TABLE queue ADD COLUMN user_id TEXT;
