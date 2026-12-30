-- Whether a mount, a folder or a chat, with all that is in it, uses the memories above it, and whether the model may write to them (server/memories.py).
ALTER TABLE mounts ADD COLUMN memory_inherit INTEGER NOT NULL DEFAULT 1;
ALTER TABLE mounts ADD COLUMN memory_contribute INTEGER NOT NULL DEFAULT 1;
ALTER TABLE folders ADD COLUMN memory_inherit INTEGER NOT NULL DEFAULT 1;
ALTER TABLE folders ADD COLUMN memory_contribute INTEGER NOT NULL DEFAULT 1;
ALTER TABLE chats ADD COLUMN memory_inherit INTEGER NOT NULL DEFAULT 1;
ALTER TABLE chats ADD COLUMN memory_contribute INTEGER NOT NULL DEFAULT 1;
