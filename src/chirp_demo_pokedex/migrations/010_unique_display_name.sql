CREATE UNIQUE INDEX IF NOT EXISTS idx_users_display_name
    ON users (display_name COLLATE NOCASE);
