-- What the user wrote during a reply stands inside that reply. The search finds it there.
DROP VIEW message_text;
CREATE VIEW message_text AS
    SELECT m.seq, m.status, group_concat(p.value ->> '$.text', char(10)) AS text
    FROM messages m, json_each(m.parts) p
    WHERE p.value ->> '$.type' = 'text' OR p.value ->> '$.said'
    GROUP BY m.seq;
