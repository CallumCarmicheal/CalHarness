-- Folders of the Library that are a Knowledge Base.
CREATE TABLE knowledge (
    path       TEXT PRIMARY KEY COLLATE NOCASE,
    about      TEXT NOT NULL DEFAULT '',
    listed     INTEGER NOT NULL DEFAULT 0,  -- the model always sees the list of its articles
    created_at INTEGER NOT NULL
);
-- What the index below holds. It is brought up to date before each search, so nothing else has to know about it.
CREATE TABLE knowledge_indexed (
    item_id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    path    TEXT NOT NULL,
    title   TEXT NOT NULL,
    about   TEXT NOT NULL DEFAULT ''
);
CREATE VIRTUAL TABLE knowledge_sections USING fts5(title, heading, text, item_id UNINDEXED, tokenize = 'porter unicode61 remove_diacritics 2');
