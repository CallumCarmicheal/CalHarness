-- Trigrams find parts of words, and also work for languages written without spaces.
CREATE VIRTUAL TABLE message_search USING fts5(text, tokenize = 'trigram');

CREATE VIEW message_text AS
    SELECT m.seq, m.status, group_concat(p.value ->> '$.text', char(10)) AS text
    FROM messages m, json_each(m.parts) p
    WHERE p.value ->> '$.type' = 'text'
    GROUP BY m.seq;

INSERT INTO message_search(rowid, text) SELECT seq, text FROM message_text;

-- A reply is indexed when it ends, not at every save while it is written.
CREATE TRIGGER message_search_add AFTER INSERT ON messages WHEN NEW.status <> 'streaming' BEGIN
    INSERT INTO message_search(rowid, text) SELECT seq, text FROM message_text WHERE seq = NEW.seq;
END;
CREATE TRIGGER message_search_change AFTER UPDATE OF parts, status ON messages WHEN NEW.status <> 'streaming' BEGIN
    DELETE FROM message_search WHERE rowid = NEW.seq;
    INSERT INTO message_search(rowid, text) SELECT seq, text FROM message_text WHERE seq = NEW.seq;
END;
CREATE TRIGGER message_search_remove AFTER DELETE ON messages BEGIN
    DELETE FROM message_search WHERE rowid = OLD.seq;
END;
