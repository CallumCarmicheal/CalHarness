-- Whether a link can be opened at the domain of the user's own reverse proxy (CALHARNESS_SHARE_DOMAIN). Unlike the temporary address this stays.
ALTER TABLE links ADD COLUMN proxied INTEGER NOT NULL DEFAULT 0;
