-- The highest number that a name of pictures ever had in a chat, such as 3 for forge:fox-3 or img:3. It only goes up, so a number never means another picture later, also when the first one was deleted.
CREATE TABLE picture_numbers (
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    name    TEXT NOT NULL,
    last    INTEGER NOT NULL,
    PRIMARY KEY (chat_id, name)
);
