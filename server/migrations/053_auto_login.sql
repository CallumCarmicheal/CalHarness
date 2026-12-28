-- Whether CALHARNESS_AUTO_LOGIN may sign this user in. Only they can say so, and the .env file cannot get around it.
ALTER TABLE users ADD COLUMN auto_login INTEGER NOT NULL DEFAULT 1;
