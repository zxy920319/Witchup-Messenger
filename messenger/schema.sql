PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS notices(
 id TEXT PRIMARY KEY, source TEXT NOT NULL, audience TEXT NOT NULL, key TEXT NOT NULL,
 revision INTEGER NOT NULL, digest TEXT NOT NULL, body TEXT, state TEXT NOT NULL,
 updated REAL NOT NULL, expires REAL, UNIQUE(source,audience,key)
);
CREATE INDEX IF NOT EXISTS expiry ON notices(state,expires);
CREATE TABLE IF NOT EXISTS recipients(
 id TEXT REFERENCES notices ON DELETE CASCADE, user TEXT, read INTEGER DEFAULT 0,
 acknowledged INTEGER DEFAULT 0, dismissed INTEGER DEFAULT 0, PRIMARY KEY(id,user)
);
CREATE TABLE IF NOT EXISTS preferences(user TEXT PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS work(
 seq INTEGER PRIMARY KEY, id TEXT REFERENCES notices ON DELETE CASCADE,
 revision INTEGER, user TEXT, destination TEXT, op TEXT, due REAL,
 state TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0, updated REAL
);
CREATE INDEX IF NOT EXISTS queue ON work(state,due);
CREATE INDEX IF NOT EXISTS deliveries ON work(id,user,destination);
CREATE UNIQUE INDEX IF NOT EXISTS one_delivery ON work(id,revision,destination,op);
CREATE TABLE IF NOT EXISTS changes(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT REFERENCES notices ON DELETE CASCADE,
 revision INTEGER, user TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS decisions(
 id TEXT PRIMARY KEY REFERENCES notices ON DELETE CASCADE, revision INTEGER, user TEXT,
 choice TEXT, created REAL, result TEXT
);
CREATE TABLE IF NOT EXISTS counters(name TEXT PRIMARY KEY, total INTEGER);
CREATE TABLE IF NOT EXISTS board_changes(user TEXT PRIMARY KEY,revision INTEGER NOT NULL,pending INTEGER NOT NULL);
