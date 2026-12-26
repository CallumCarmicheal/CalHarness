-- General settings this chat changes for itself. "plugins" holds the same for each plugin.
ALTER TABLE chats ADD COLUMN overrides TEXT NOT NULL DEFAULT '{}';
