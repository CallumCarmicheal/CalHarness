-- When a workspace with a password locks by itself, beside the time in `relock`: after so many minutes without anyone there, once no window is in it any more, and once CalHarness is closed in the browser.
ALTER TABLE workspaces ADD COLUMN lock_away INTEGER;
ALTER TABLE workspaces ADD COLUMN lock_left INTEGER NOT NULL DEFAULT 0;
ALTER TABLE workspaces ADD COLUMN lock_closed INTEGER NOT NULL DEFAULT 0;

-- What somebody began to write in a workspace with a password. The browser keeps nothing of it, so that it cannot be read there while the workspace is locked. Without a chat it is for the next new one.
CREATE TABLE drafts (
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    chat_id      TEXT REFERENCES chats(id) ON DELETE CASCADE,
    text         TEXT NOT NULL,
    files        TEXT NOT NULL
);
CREATE INDEX drafts_of ON drafts(user_id, workspace_id);
CREATE INDEX drafts_chat ON drafts(chat_id);
