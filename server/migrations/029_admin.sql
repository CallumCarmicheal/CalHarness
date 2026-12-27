-- Switched off: nobody signs in with it, and nothing is deleted. And when somebody was last there, also after signing out.
ALTER TABLE users ADD COLUMN off INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN seen_at INTEGER;
UPDATE users SET seen_at = (SELECT max(used_at) FROM sessions WHERE user_id = users.id);
-- Each time an administrator looked at CalHarness as somebody else. That user can see it too.
CREATE TABLE looks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT NOT NULL,      -- whose chats were open
    by_id      TEXT NOT NULL,
    by_name    TEXT NOT NULL,      -- as it was then, since that user may be gone
    started_at INTEGER NOT NULL,
    ended_at   INTEGER             -- NULL while it goes on
);
CREATE INDEX looks_user ON looks(user_id, started_at);
