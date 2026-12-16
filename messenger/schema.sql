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

CREATE TABLE IF NOT EXISTS reminders(
 id TEXT REFERENCES notices ON DELETE CASCADE,user TEXT,revision INTEGER,due REAL,
 PRIMARY KEY(id,user));
CREATE TABLE IF NOT EXISTS push_devices(
 device TEXT PRIMARY KEY,user TEXT NOT NULL,subscription TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS push_queue(
 device TEXT REFERENCES push_devices ON DELETE CASCADE,id TEXT REFERENCES notices ON DELETE CASCADE,
 revision INTEGER NOT NULL,due REAL NOT NULL, PRIMARY KEY(device,id));
CREATE INDEX IF NOT EXISTS push_due ON push_queue(due);
