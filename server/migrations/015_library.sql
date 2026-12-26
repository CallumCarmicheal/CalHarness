-- Files of the app itself. A folder is only part of a name; library_folders holds the ones made by hand, so that they may be empty.
CREATE TABLE library_items (
    id         TEXT PRIMARY KEY,    -- of an attached file: the id of its message part
    path       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('text', 'image')),
    about      TEXT NOT NULL DEFAULT '',
    origin     TEXT NOT NULL CHECK (origin IN ('attached', 'user', 'model')),
    chat_id    TEXT,                -- where it was made; that chat may be gone
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    deleted_at INTEGER              -- hidden, but still there
);
CREATE UNIQUE INDEX library_path ON library_items(path COLLATE NOCASE) WHERE deleted_at IS NULL;

CREATE TABLE library_versions (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    id         TEXT NOT NULL UNIQUE,  -- the name of its file in data/library
    item_id    TEXT NOT NULL REFERENCES library_items(id) ON DELETE CASCADE,
    media      TEXT,                  -- an image is kept in data/media instead
    size       INTEGER NOT NULL,      -- characters of a text, bytes of an image
    start      TEXT NOT NULL DEFAULT '',
    by         TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX library_versions_item ON library_versions(item_id, seq);

CREATE TABLE library_folders (path TEXT PRIMARY KEY COLLATE NOCASE);
