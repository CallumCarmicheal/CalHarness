-- Memories of a folder, a mount and a workspace, next to those of a chat (server/memories.py). `number` is never used again, so a name such as W3 stays clear.
CREATE TABLE place_memories (
    number     INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    place      TEXT NOT NULL,
    headline   TEXT NOT NULL,
    text       TEXT NOT NULL,
    always     INTEGER NOT NULL DEFAULT 0,
    by         TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    last_call  TEXT NOT NULL DEFAULT ''
);
CREATE INDEX place_memories_place ON place_memories(kind, place);

ALTER TABLE memories ADD COLUMN headline TEXT NOT NULL DEFAULT '';
ALTER TABLE memories ADD COLUMN always INTEGER NOT NULL DEFAULT 0;

-- Whether there are memories at all, and on which levels. Nothing chosen: the workspace and the chat.
ALTER TABLE workspaces ADD COLUMN memory_on INTEGER NOT NULL DEFAULT 1;
ALTER TABLE workspaces ADD COLUMN memory_levels TEXT;

-- What was not moved before goes with its place.
CREATE TRIGGER folder_memories AFTER DELETE ON folders BEGIN
    DELETE FROM place_memories WHERE kind = 'folder' AND place = OLD.id;
END;
CREATE TRIGGER mount_memories AFTER DELETE ON mounts BEGIN
    DELETE FROM place_memories WHERE kind = 'mount' AND place = OLD.id;
END;
CREATE TRIGGER workspace_memories AFTER DELETE ON workspaces BEGIN
    DELETE FROM place_memories WHERE kind = 'workspace' AND place = OLD.id;
END;
