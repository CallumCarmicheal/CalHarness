-- A link can have a password whoever may open it, so that is no kind of access of its own any more.
UPDATE links SET access = 'open' WHERE access = 'password';
-- With `seal`, `data` can only be read with the password (server/seal.py). `about` is what has to stay readable of it: how much it is, and the names of its pictures.
ALTER TABLE links ADD COLUMN seal TEXT;
ALTER TABLE links ADD COLUMN about TEXT;
