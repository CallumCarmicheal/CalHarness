-- An article that every chat gets in full, in each chat that uses its Knowledge Base.
ALTER TABLE library_items ADD COLUMN always INTEGER NOT NULL DEFAULT 0;
