-- What the model may call a user, and whether it is told a name at all: the nickname, or without one the name of the account.
ALTER TABLE users ADD COLUMN nickname TEXT;
ALTER TABLE users ADD COLUMN tell_name INTEGER NOT NULL DEFAULT 0;
