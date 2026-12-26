-- Messages the model always gets as they were, also when notes stand for them.
ALTER TABLE messages ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
