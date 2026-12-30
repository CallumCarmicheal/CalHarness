-- When the user locked CalHarness in this browser. It stays so after a restart, until the password is given.
ALTER TABLE sessions ADD COLUMN locked_at INTEGER;
