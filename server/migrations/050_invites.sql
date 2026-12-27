-- Links with which somebody makes an account, or gives an account a new password. Each works once: the row goes when it is used.
CREATE TABLE invites (
    id         TEXT PRIMARY KEY,
    key        TEXT NOT NULL UNIQUE,   -- SHA-256 of what stands in the link
    user_id    TEXT,                   -- NULL: a new account. Else whose password it is for
    name       TEXT NOT NULL DEFAULT '',
    email      TEXT NOT NULL DEFAULT '',
    admin      INTEGER NOT NULL DEFAULT 0,
    computer   INTEGER NOT NULL DEFAULT 0,
    by_id      TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
