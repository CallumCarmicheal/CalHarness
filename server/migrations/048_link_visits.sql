-- Who opened a shared link. One entry for each visit, for 30 days, and the sums of each day for as long as the link is there. No addresses are kept.
CREATE TABLE link_visits (
    id      INTEGER PRIMARY KEY,
    token   TEXT NOT NULL REFERENCES links(token) ON DELETE CASCADE,
    kind    TEXT NOT NULL,            -- open, wrong (password), download, over (it had ended already), preview (a program that draws a card for it)
    at      INTEGER NOT NULL,
    last_at INTEGER NOT NULL,
    count   INTEGER NOT NULL,         -- of the same visitor within half an hour
    user_id TEXT,                     -- when they are signed in
    browser TEXT NOT NULL,
    outside INTEGER NOT NULL          -- through the temporary address
);
CREATE INDEX link_visits_token ON link_visits(token, at);
CREATE TABLE link_days (
    token TEXT NOT NULL REFERENCES links(token) ON DELETE CASCADE,
    day   TEXT NOT NULL,              -- in the time of this computer
    kind  TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (token, day, kind)
);
ALTER TABLE links ADD COLUMN seen_at INTEGER NOT NULL DEFAULT 0;  -- up to when its owner has looked at the visits
ALTER TABLE links ADD COLUMN tell INTEGER NOT NULL DEFAULT 1;     -- whether the owner is told of new ones
