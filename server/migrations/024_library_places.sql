-- Each workspace has a Library of its own, which only its owner sees. What was there goes to the first workspace of the first user, except files of messages in another one.
ALTER TABLE library_items ADD COLUMN workspace_id TEXT NOT NULL DEFAULT '';
CREATE TEMP TABLE home AS SELECT id FROM workspaces WHERE user_id = 'first' ORDER BY position, created_at LIMIT 1;
UPDATE library_items SET workspace_id = coalesce(
    (SELECT c.workspace_id FROM chats c JOIN workspaces w ON w.id = c.workspace_id WHERE c.id = library_items.chat_id AND w.user_id = 'first'
        AND library_items.origin = 'attached' AND substr(library_items.path, 1, 12) = 'Attachments/' COLLATE NOCASE),
    (SELECT id FROM home), 'default');
DROP INDEX library_path;
CREATE UNIQUE INDEX library_path ON library_items(workspace_id, path COLLATE NOCASE) WHERE deleted_at IS NULL;

ALTER TABLE library_folders RENAME TO old_folders;
CREATE TABLE library_folders (workspace_id TEXT NOT NULL, path TEXT NOT NULL COLLATE NOCASE, PRIMARY KEY (workspace_id, path));
INSERT INTO library_folders SELECT coalesce((SELECT id FROM home), 'default'), path FROM old_folders;
DROP TABLE old_folders;

ALTER TABLE library_order RENAME TO old_order;
CREATE TABLE library_order (
    workspace_id TEXT NOT NULL,
    folder       TEXT NOT NULL COLLATE NOCASE,
    name         TEXT NOT NULL COLLATE NOCASE,
    position     INTEGER NOT NULL,
    PRIMARY KEY (workspace_id, folder, name)
);
INSERT INTO library_order SELECT coalesce((SELECT id FROM home), 'default'), folder, name, position FROM old_order;
DROP TABLE old_order;

ALTER TABLE knowledge RENAME TO old_knowledge;
CREATE TABLE knowledge (
    workspace_id TEXT NOT NULL,
    path         TEXT NOT NULL COLLATE NOCASE,
    about        TEXT NOT NULL DEFAULT '',
    listed       INTEGER NOT NULL DEFAULT 0,  -- the model always sees the list of its articles
    created_at   INTEGER NOT NULL,
    PRIMARY KEY (workspace_id, path)
);
INSERT INTO knowledge SELECT coalesce((SELECT id FROM home), 'default'), path, about, listed, created_at FROM old_knowledge;
DROP TABLE old_knowledge;
DROP TABLE home;
