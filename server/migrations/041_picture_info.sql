-- Which pictures were looked through for what a generator wrote into them, so no file is read twice. `found` is as `library_items.made`, or nothing.
CREATE TABLE picture_info (
    media TEXT PRIMARY KEY,
    found TEXT
);
