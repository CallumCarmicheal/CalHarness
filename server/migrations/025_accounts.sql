-- People sign in with their email. Those who were there before can go on with their name until they add one.
ALTER TABLE users ADD COLUMN email TEXT COLLATE NOCASE;
CREATE UNIQUE INDEX users_email ON users(email) WHERE email IS NOT NULL;
