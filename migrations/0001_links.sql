CREATE TABLE links (
    id              INTEGER PRIMARY KEY,
    destination_url TEXT NOT NULL,
    destination_key TEXT NOT NULL COLLATE BINARY UNIQUE,
    clicks          INTEGER NOT NULL DEFAULT 0 CHECK (clicks >= 0)
);

CREATE TABLE link_codes (
    seq     INTEGER PRIMARY KEY,
    link_id INTEGER NOT NULL REFERENCES links(id),
    code    TEXT NOT NULL COLLATE BINARY UNIQUE
);

CREATE INDEX idx_link_codes_link_seq
    ON link_codes (link_id, seq DESC);

CREATE VIEW current_links AS
SELECT l.id, l.destination_key, l.destination_url, c.code, l.clicks,
       c.seq AS revision
FROM links AS l
JOIN link_codes AS c ON c.seq = (
    SELECT h.seq
    FROM link_codes AS h
    WHERE h.link_id = l.id
    ORDER BY h.seq DESC
    LIMIT 1
);
