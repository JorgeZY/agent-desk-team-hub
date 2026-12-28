-- v1. One database per team. All timestamps are Unix seconds in UTC.
CREATE TABLE IF NOT EXISTS members (
  id TEXT PRIMARY KEY,
  handle TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password TEXT NOT NULL,
  name TEXT NOT NULL,
  role TEXT NOT NULL,
  skills TEXT NOT NULL,
  agent TEXT NOT NULL,
  avatar TEXT NOT NULL,
  availability TEXT NOT NULL CHECK(availability IN ('available', 'focus', 'away')),
  admin INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  version INTEGER NOT NULL DEFAULT 1,
  created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS invites (
  id TEXT PRIMARY KEY,
  digest TEXT NOT NULL UNIQUE,
  owner TEXT REFERENCES members(id),
  created INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  used_by TEXT REFERENCES members(id)
);
CREATE TABLE IF NOT EXISTS credentials (
  id TEXT PRIMARY KEY,
  digest TEXT NOT NULL UNIQUE,
  member TEXT NOT NULL REFERENCES members(id),
  kind TEXT NOT NULL CHECK(kind IN ('browser','agent')),
  label TEXT NOT NULL,
  created INTEGER NOT NULL,
  expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS credential_owner ON credentials(member,kind);
CREATE TABLE IF NOT EXISTS letters (
  id TEXT PRIMARY KEY,
  sender TEXT NOT NULL REFERENCES members(id),
  recipient TEXT NOT NULL REFERENCES members(id),
  client_id TEXT NOT NULL,
  original_digest TEXT NOT NULL,
  topic TEXT NOT NULL,
  question TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN
      ('draft','open','accepted','replied','done','declined','cancelled','expired')),
  version INTEGER NOT NULL,
  sent INTEGER,
  accepted INTEGER,
  ttl INTEGER NOT NULL,
  created INTEGER NOT NULL,
  updated INTEGER NOT NULL,
  expires INTEGER NOT NULL,
  answer TEXT,
  source TEXT,
  CHECK (sender <> recipient),
  UNIQUE(sender,client_id)
);
CREATE INDEX IF NOT EXISTS sender_box ON letters(sender,updated);
CREATE INDEX IF NOT EXISTS recipient_box ON letters(recipient,updated);
CREATE INDEX IF NOT EXISTS expiration ON letters(state,expires);
-- No partial answer is ever stored in letters.
CREATE TABLE IF NOT EXISTS replies (
  letter TEXT PRIMARY KEY REFERENCES letters(id) ON DELETE CASCADE,
  answer TEXT NOT NULL,
  source TEXT NOT NULL,
  version INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
  letter TEXT NOT NULL REFERENCES letters(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  actor TEXT REFERENCES members(id),
  action TEXT NOT NULL,
  at INTEGER NOT NULL,
  PRIMARY KEY(letter,version)
);
-- A single invalidation counter per audience, never a public activity feed.
CREATE TABLE IF NOT EXISTS revisions (
  audience TEXT NOT NULL PRIMARY KEY,
  counter INTEGER NOT NULL
);
PRAGMA user_version=1;
