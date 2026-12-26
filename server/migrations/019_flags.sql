-- Reading, writing and executing are flags of their own: any of the letters r, w and x, in this order.
-- Those of a mount are what a new chat starts with.
CREATE TABLE mounts_new (
    id           TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    name         TEXT NOT NULL,
    path         TEXT NOT NULL,
    access       TEXT NOT NULL DEFAULT 'r' CHECK (access IN ('', 'r', 'w', 'x', 'rw', 'rx', 'wx', 'rwx')),
    position     INTEGER NOT NULL
);
INSERT INTO mounts_new SELECT id, workspace_id, name, path, CASE access WHEN 'run' THEN 'rwx' WHEN 'write' THEN 'rw' ELSE 'r' END, position FROM mounts;
DROP TABLE mounts;
ALTER TABLE mounts_new RENAME TO mounts;
-- What each chat may do where, by the id of a mount or the full path of another folder. It asks for what is not named.
ALTER TABLE chats ADD COLUMN access TEXT NOT NULL DEFAULT '{}';
UPDATE chats SET access = (SELECT json_group_object(m.id, m.access) FROM mounts m WHERE m.id = chats.mount_id);
