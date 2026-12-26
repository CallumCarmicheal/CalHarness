-- The chat that an agent works for. It goes when that chat goes.
ALTER TABLE chats ADD COLUMN parent_id TEXT;
CREATE INDEX chats_by_parent ON chats(parent_id) WHERE parent_id IS NOT NULL;
