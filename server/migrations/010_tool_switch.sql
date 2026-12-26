-- What a tool was set to before it was turned off, so that turning it on again brings that back.
ALTER TABLE tool_permissions ADD COLUMN before TEXT NOT NULL DEFAULT 'ask' CHECK (before IN ('ask', 'allow'));
