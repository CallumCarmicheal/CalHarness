ALTER TABLE chats ADD COLUMN servers TEXT;  -- JSON list of tool sources. NULL means: the ones on for new chats.
