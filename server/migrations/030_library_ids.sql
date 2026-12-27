-- Folders of the Library have ids that stay when they are renamed or moved, as the files in them do. Files are named by `library_items.id`.
-- A row outlives its folder, so a folder that is restored is the same one again. Two rows can have one path, after a folder was moved into another.
CREATE TABLE library_places (
    id           TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    path         TEXT NOT NULL COLLATE NOCASE
);
CREATE INDEX library_places_path ON library_places(workspace_id, path);
-- Every folder there is: those made by hand, Knowledge Bases, and all that are part of the name of a file.
INSERT INTO library_places(id, workspace_id, path)
WITH RECURSIVE
    known(workspace_id, path) AS (
        SELECT workspace_id, path || '/' FROM library_folders UNION SELECT workspace_id, path || '/' FROM knowledge UNION SELECT workspace_id, path FROM library_items),
    cut(workspace_id, folder, rest) AS (
        SELECT workspace_id, '', path FROM known
        UNION
        SELECT workspace_id, folder || CASE folder WHEN '' THEN '' ELSE '/' END || substr(rest, 1, instr(rest, '/') - 1), substr(rest, instr(rest, '/') + 1) FROM cut WHERE instr(rest, '/') > 0)
SELECT lower(hex(randomblob(6))), workspace_id, folder FROM cut WHERE folder <> '' GROUP BY workspace_id, folder COLLATE NOCASE;

-- How a picture was made: its prompt, seed and other settings, and whether it was stopped before it was finished. JSON, see `library.file_made`.
ALTER TABLE library_items ADD COLUMN made TEXT;
