-- What is deleted from the Library is gone. Before this it was only hidden. The names of the files that go with it are kept until the app has deleted them, see Api.finish_deleting.
CREATE TABLE library_gone (version TEXT, media TEXT);
INSERT INTO library_gone SELECT CASE WHEN v.media IS NULL THEN v.id END, v.media FROM library_versions v JOIN library_items i ON i.id = v.item_id WHERE i.deleted_at IS NOT NULL;
DELETE FROM links WHERE kind = 'file' AND target IN (SELECT id FROM library_items WHERE deleted_at IS NOT NULL);
DELETE FROM library_versions WHERE item_id IN (SELECT id FROM library_items WHERE deleted_at IS NOT NULL);
DELETE FROM library_items WHERE deleted_at IS NOT NULL;
DELETE FROM library_drafts WHERE item_id NOT IN (SELECT id FROM library_items);
DELETE FROM knowledge_indexed WHERE item_id NOT IN (SELECT id FROM library_items);
DELETE FROM knowledge_sections WHERE item_id NOT IN (SELECT id FROM library_items);
DELETE FROM picture_info WHERE media NOT IN (SELECT media FROM library_versions WHERE media IS NOT NULL);
DROP INDEX library_path;
CREATE UNIQUE INDEX library_path ON library_items(workspace_id, path COLLATE NOCASE);
ALTER TABLE library_items DROP COLUMN deleted_at;
