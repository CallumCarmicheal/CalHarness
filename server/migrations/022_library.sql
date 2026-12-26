-- The folder for files of messages is called Attachments now. Where that name is taken already, the id keeps both.
UPDATE OR IGNORE library_items SET path = 'Attachments/' || substr(path, 10) WHERE substr(path, 1, 9) = 'Attached/' COLLATE NOCASE;
UPDATE library_items SET path = 'Attachments/' || id || ' ' || replace(substr(path, 10), '/', ' ') WHERE substr(path, 1, 9) = 'Attached/' COLLATE NOCASE;
UPDATE OR REPLACE library_folders SET path = 'Attachments' || substr(path, 9) WHERE path = 'Attached' OR substr(path, 1, 9) = 'Attached/' COLLATE NOCASE;
UPDATE OR REPLACE knowledge SET path = 'Attachments' || substr(path, 9) WHERE path = 'Attached' OR substr(path, 1, 9) = 'Attached/' COLLATE NOCASE;

-- What a model wrote about a file while nothing else was to do. `about` stays what a person or the model said on purpose.
ALTER TABLE library_items ADD COLUMN summary TEXT NOT NULL DEFAULT '';
ALTER TABLE library_items ADD COLUMN tags TEXT NOT NULL DEFAULT '';
ALTER TABLE library_items ADD COLUMN summary_of TEXT;  -- the version it is about

-- Where such a description stands that was interrupted, or why there is none.
CREATE TABLE library_drafts (
    item_id TEXT PRIMARY KEY REFERENCES library_items(id) ON DELETE CASCADE,
    version TEXT NOT NULL,
    model   TEXT NOT NULL,
    notes   TEXT NOT NULL DEFAULT '[]',  -- on the pieces of a long text that were read
    text    TEXT NOT NULL DEFAULT '',    -- what was written of the next one
    failed  INTEGER NOT NULL DEFAULT 0
);

-- Files and folders that were put in an order by hand. All others follow by name.
CREATE TABLE library_order (
    folder   TEXT NOT NULL COLLATE NOCASE,
    name     TEXT NOT NULL COLLATE NOCASE,
    position INTEGER NOT NULL,
    PRIMARY KEY (folder, name)
);
