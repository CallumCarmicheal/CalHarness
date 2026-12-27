-- Knowledge Bases of "All workspaces" that the chats of a workspace do not use: a list of paths, as JSON.
ALTER TABLE workspaces ADD COLUMN knowledge_off TEXT;
