-- The folder of the Library that the pictures of a chat go into (library.made_in). `place` is the id of the folder, which it keeps under another name.
CREATE TABLE made_folders (
    chat_id  TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    plugin   TEXT NOT NULL,
    template TEXT NOT NULL,
    place    TEXT NOT NULL,
    PRIMARY KEY (chat_id, plugin)
);
