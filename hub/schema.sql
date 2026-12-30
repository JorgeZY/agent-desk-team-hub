-- v1 base. One database per team. All timestamps are Unix seconds in UTC.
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
-- v1 -> v2 is additive. A missing route always denotes a classic member letter.
CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY,
  owner TEXT NOT NULL REFERENCES members(id),
  binding TEXT NOT NULL,
  name TEXT NOT NULL,
  name_key TEXT NOT NULL,
  mission TEXT NOT NULL,
  skills TEXT NOT NULL,
  project TEXT NOT NULL,
  avatar TEXT NOT NULL,
  paused INTEGER NOT NULL DEFAULT 0,
  version INTEGER NOT NULL DEFAULT 1,
  created INTEGER NOT NULL,
  seen INTEGER NOT NULL DEFAULT 0,
  lease TEXT REFERENCES credentials(id) ON DELETE SET NULL,
  UNIQUE(owner,name_key)
);
CREATE INDEX IF NOT EXISTS agent_binding ON agents(owner,binding);
-- The immutable agent ID is the destination. Copy its public job description at
-- draft time, so neither a rename nor a later edit changes what was requested.
CREATE TABLE IF NOT EXISTS letter_routes (
  letter TEXT PRIMARY KEY REFERENCES letters(id) ON DELETE CASCADE,
  agent_id TEXT NOT NULL REFERENCES agents(id),
  agent_version INTEGER NOT NULL,
  agent_name TEXT NOT NULL,
  project TEXT NOT NULL,
  mission TEXT NOT NULL,
  picked_at INTEGER,
  origin TEXT
);
CREATE INDEX IF NOT EXISTS agent_box ON letter_routes(agent_id);
-- v3. No plaintext pairing codes or client secrets are retained by the service.
CREATE TABLE IF NOT EXISTS pairing (
  claim TEXT PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  expires INTEGER NOT NULL,
  approved_by TEXT REFERENCES credentials(id) ON DELETE CASCADE,
  with_desk INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS connections (
  credential TEXT PRIMARY KEY REFERENCES credentials(id) ON DELETE CASCADE,
  scope TEXT NOT NULL CHECK(scope IN ('plugin','screen')),
  parent TEXT REFERENCES credentials(id) ON DELETE CASCADE,
  seen INTEGER NOT NULL DEFAULT 0
);
-- Revoking a plugin also revokes its optional display credential.
CREATE TRIGGER IF NOT EXISTS disconnect_screen BEFORE DELETE ON credentials
BEGIN
  DELETE FROM credentials WHERE id IN
    (SELECT credential FROM connections WHERE parent=OLD.id);
END;
CREATE TABLE IF NOT EXISTS plugin_mail (
  letter TEXT PRIMARY KEY REFERENCES letters(id) ON DELETE CASCADE
);
-- Existing roles can opt in from their original project without changing the binding.
CREATE TABLE IF NOT EXISTS plugin_agents (
  agent TEXT PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE
);
-- v4. A pre-existing display grant never gains access to titles by upgrading.
CREATE TABLE IF NOT EXISTS screen_topics (
  credential TEXT PRIMARY KEY REFERENCES connections(credential) ON DELETE CASCADE
);
-- v5. The visitor is presentation only. Sending and replying still use the
-- two original routes. Old questions have no row and use the public profile.
CREATE TABLE IF NOT EXISTS letter_portraits (
  letter TEXT PRIMARY KEY REFERENCES plugin_mail(letter) ON DELETE CASCADE,
  sender_avatar TEXT NOT NULL,
  from_agent TEXT,
  target_avatar TEXT NOT NULL
);
-- v6. Remember which side requires independent review across service restarts,
-- policy changes and backup restore. No credentials, excerpts or job data.
CREATE TABLE IF NOT EXISTS isolated_agents (
  agent TEXT PRIMARY KEY REFERENCES plugin_agents(agent) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS isolated_participants (
  letter TEXT NOT NULL REFERENCES plugin_mail(letter) ON DELETE CASCADE,
  member TEXT NOT NULL REFERENCES members(id),
  PRIMARY KEY (letter,member)
);
-- v7. Preferences survive restarts. Administrative requirements never
-- overwrite a personal choice. Epochs close permits across a round trip.
CREATE TABLE IF NOT EXISTS member_modes (
  member TEXT PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE,
  isolated INTEGER NOT NULL DEFAULT 0 CHECK(isolated IN (0,1)),
  forced INTEGER NOT NULL DEFAULT 0 CHECK(forced IN (0,1)),
  revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0),
  epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch >= 0)
);
CREATE TABLE IF NOT EXISTS team_mode (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  forced INTEGER NOT NULL DEFAULT 0 CHECK(forced IN (0,1)),
  revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0)
);
INSERT OR IGNORE INTO team_mode(singleton) VALUES(1);
-- v8. The previous deployment policy, plus the exact scope a human approved.
-- Both are local to this database. Claims remain hashes, never bearer secrets.
CREATE TABLE IF NOT EXISTS deployment (
  singleton INTEGER PRIMARY KEY CHECK(singleton=1),
  protected TEXT NOT NULL,
  draining TEXT NOT NULL,
  mixed INTEGER NOT NULL CHECK(mixed IN (0,1))
);
CREATE TABLE IF NOT EXISTS pairing_policy (
  claim TEXT PRIMARY KEY REFERENCES pairing(claim) ON DELETE CASCADE,
  member TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
  epoch INTEGER NOT NULL CHECK(epoch >= 0),
  isolated INTEGER NOT NULL CHECK(isolated IN (0,1)),
  scope INTEGER NOT NULL CHECK(scope IN (0,1,2))
);
PRAGMA user_version=8;
