PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    bio TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('teach', 'learn')),
    category TEXT NOT NULL DEFAULT 'General',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, name, mode)
);

CREATE TABLE IF NOT EXISTS connections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    requester_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (requester_id != recipient_id),
    UNIQUE(requester_id, recipient_id)
);

-- Enforce one connection/request row per unordered pair, regardless of direction.
CREATE TRIGGER IF NOT EXISTS prevent_duplicate_connection_pair
BEFORE INSERT ON connections
WHEN EXISTS (
    SELECT 1 FROM connections
    WHERE min(requester_id, recipient_id) = min(NEW.requester_id, NEW.recipient_id)
      AND max(requester_id, recipient_id) = max(NEW.requester_id, NEW.recipient_id)
)
BEGIN
    SELECT RAISE(ABORT, 'connection pair already exists');
END;

CREATE TABLE IF NOT EXISTS learning_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    host_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    guest_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (host_id != guest_id)
);

CREATE INDEX IF NOT EXISTS idx_skills_user_mode ON skills(user_id, mode);
CREATE INDEX IF NOT EXISTS idx_connections_recipient_status ON connections(recipient_id, status);
CREATE INDEX IF NOT EXISTS idx_sessions_participants ON learning_sessions(host_id, guest_id, starts_at);
