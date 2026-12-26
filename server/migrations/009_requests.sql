-- Numbers about our own requests to LM Studio, so the monitor still knows them after a restart. No text.
CREATE TABLE requests (id TEXT PRIMARY KEY, ended REAL NOT NULL, data TEXT NOT NULL);
CREATE INDEX requests_by_time ON requests(ended);
