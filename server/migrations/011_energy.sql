-- Electricity our own requests took, one row per local day. The price is applied when it is shown.
CREATE TABLE energy (day TEXT PRIMARY KEY, wh REAL NOT NULL, requests INTEGER NOT NULL, tokens INTEGER NOT NULL);
