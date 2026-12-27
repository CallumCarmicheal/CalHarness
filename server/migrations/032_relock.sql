-- After how many hours a workspace with a password asks for it again, although the session goes on. NULL means only when it is locked or CalHarness restarts.
ALTER TABLE workspaces ADD COLUMN relock INTEGER;
