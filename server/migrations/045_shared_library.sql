-- "All workspaces" in the Library: a part of it that belongs to the user, see library.ROOT. A folder that has this name already gets another one.
ALTER TABLE workspaces ADD COLUMN shared_library INTEGER NOT NULL DEFAULT 1;
UPDATE OR REPLACE library_items SET path = 'All workspaces (own)' || substr(path, 15) WHERE path = 'All workspaces' COLLATE NOCASE OR substr(path, 1, 15) = 'All workspaces/' COLLATE NOCASE;
UPDATE OR REPLACE library_folders SET path = 'All workspaces (own)' || substr(path, 15) WHERE path = 'All workspaces' COLLATE NOCASE OR substr(path, 1, 15) = 'All workspaces/' COLLATE NOCASE;
UPDATE OR REPLACE library_places SET path = 'All workspaces (own)' || substr(path, 15) WHERE path = 'All workspaces' COLLATE NOCASE OR substr(path, 1, 15) = 'All workspaces/' COLLATE NOCASE;
UPDATE OR REPLACE knowledge SET path = 'All workspaces (own)' || substr(path, 15) WHERE path = 'All workspaces' COLLATE NOCASE OR substr(path, 1, 15) = 'All workspaces/' COLLATE NOCASE;
UPDATE OR REPLACE library_order SET folder = 'All workspaces (own)' || substr(folder, 15) WHERE folder = 'All workspaces' COLLATE NOCASE OR substr(folder, 1, 15) = 'All workspaces/' COLLATE NOCASE;
UPDATE OR REPLACE library_order SET name = 'All workspaces (own)' WHERE folder = '' AND name = 'All workspaces' COLLATE NOCASE;
