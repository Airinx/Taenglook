PRAGMA foreign_keys = ON;

-- Accounts. A visitor who is not logged in is a Guest and has no row here.
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT NOT NULL UNIQUE,
    username        TEXT NOT NULL UNIQUE,
    display_name    TEXT NOT NULL,
    bio             TEXT NOT NULL DEFAULT '',
    password_hash   TEXT,                 -- NULL for Google-only accounts. Never plain text.
    google_sub      TEXT UNIQUE,          -- Google account id after "Sign in with Google"
    email_verified  INTEGER NOT NULL DEFAULT 0,
    role            TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'banned')),
    totp_secret     TEXT,                 -- Google Authenticator secret (2FA)
    totp_enabled    INTEGER NOT NULL DEFAULT 0,
    payout_account  TEXT NOT NULL DEFAULT '',
    policy_version  INTEGER NOT NULL DEFAULT 0,   -- poster policy the member accepted (0 = not yet)
    policy_accepted_at TEXT,
    failed_logins   INTEGER NOT NULL DEFAULT 0,
    locked_until    TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    last_login_at   TEXT
);

-- Server-side sessions. The browser only holds a random id in a cookie;
-- everything else lives here, and rows past expires_at are rejected.
CREATE TABLE IF NOT EXISTS sessions (
    id_hash      TEXT PRIMARY KEY,        -- SHA-256 of the cookie value
    user_id      INTEGER REFERENCES users(id) ON DELETE CASCADE,
    data         TEXT NOT NULL DEFAULT '{}',
    created_at   TEXT NOT NULL,
    last_seen    TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    ip           TEXT NOT NULL DEFAULT '',
    user_agent   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS looks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    occasion    TEXT NOT NULL,
    style       TEXT NOT NULL,
    gender      TEXT NOT NULL DEFAULT 'unisex',  -- 'women', 'men' or 'unisex' (anyone)
    sizes       TEXT NOT NULL DEFAULT '',     -- comma list, e.g. "S,M"
    status      TEXT NOT NULL DEFAULT 'live' CHECK (status IN ('draft', 'live', 'hidden', 'removed')),
    approval    TEXT NOT NULL DEFAULT 'approved',  -- 'pending' until an admin approves links we can't convert automatically
    approval_reason TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_looks_status ON looks(status, occasion);

CREATE TABLE IF NOT EXISTS look_photos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    look_id   INTEGER NOT NULL REFERENCES looks(id) ON DELETE CASCADE,
    path      TEXT NOT NULL,
    position  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    look_id      INTEGER NOT NULL REFERENCES looks(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    platform     TEXT NOT NULL,
    url          TEXT NOT NULL,
    price        INTEGER NOT NULL,
    size         TEXT NOT NULL DEFAULT '',
    fit_note     TEXT NOT NULL DEFAULT '',
    link_status  TEXT NOT NULL DEFAULT 'unchecked' CHECK (link_status IN ('unchecked', 'verified', 'rejected', 'broken')),
    affiliate_url    TEXT,                    -- the site's own affiliate link (Lazada API or pasted by an admin)
    affiliate_source TEXT NOT NULL DEFAULT '', -- 'lazada_api' or 'manual'
    affiliate_error  TEXT NOT NULL DEFAULT '',
    commission       TEXT NOT NULL DEFAULT '',   -- Lazada's rate for our link, e.g. 9%
    price_checked_at TEXT,                    -- last time the price was read from the shop (Lazada)
    reject_reason    TEXT NOT NULL DEFAULT '', -- why an admin rejected the link (shown to the poster)
    position     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS saves (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    look_id     INTEGER NOT NULL REFERENCES looks(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, look_id)
);

CREATE TABLE IF NOT EXISTS clicks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    look_id     INTEGER NOT NULL REFERENCES looks(id) ON DELETE CASCADE,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_clicks_look ON clicks(look_id, created_at);

CREATE TABLE IF NOT EXISTS reports (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    look_id      INTEGER NOT NULL REFERENCES looks(id) ON DELETE CASCADE,
    reporter_id  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reason       TEXT NOT NULL,
    details      TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    resolved_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    resolved_at  TEXT
);

-- Every admin action is written here so the team can explain who did what.
CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action      TEXT NOT NULL,
    target      TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Messages to a member, e.g. "an admin rejected a link in your look, because ...".
CREATE TABLE IF NOT EXISTS notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    message     TEXT NOT NULL,
    reason      TEXT NOT NULL DEFAULT '',
    link        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    read_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, read_at);
