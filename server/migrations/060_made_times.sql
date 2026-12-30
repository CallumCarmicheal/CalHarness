-- How long plugins took for pictures, to say when the next ones are ready. Only the last ones of each kind are kept, see times.py.
CREATE TABLE made_times (
    id      INTEGER PRIMARY KEY,
    plugin  TEXT NOT NULL,
    profile TEXT NOT NULL,  -- a hash of what decides how long it takes, such as the model and the size
    seconds REAL NOT NULL,
    at      INTEGER NOT NULL
);
CREATE INDEX made_times_of ON made_times(plugin, profile, id);
