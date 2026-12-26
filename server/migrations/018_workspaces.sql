CREATE TABLE workspaces (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    system_prompt TEXT,              -- NULL means: use the general one
    position      INTEGER NOT NULL,
    created_at    INTEGER NOT NULL
);
-- A folder of this computer that the chats of a workspace can work in.
CREATE TABLE mounts (
    id           TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    name         TEXT NOT NULL,
    path         TEXT NOT NULL,
    access       TEXT NOT NULL DEFAULT 'read' CHECK (access IN ('read', 'write', 'run')),
    position     INTEGER NOT NULL
);
-- Only sorts chats. Without a mount it is in the section of the ordinary chats.
CREATE TABLE folders (
    id           TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    mount_id     TEXT,
    parent_id    TEXT,
    name         TEXT NOT NULL,
    position     INTEGER NOT NULL
);
INSERT INTO workspaces(id, name, position, created_at) VALUES ('default', 'My chats', 0, CAST(strftime('%s', 'now') AS INTEGER) * 1000);
ALTER TABLE chats ADD COLUMN workspace_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE chats ADD COLUMN mount_id TEXT;
ALTER TABLE chats ADD COLUMN folder_id TEXT;
