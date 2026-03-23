CREATE TABLE team_roster (
    user_id    INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    party_json TEXT    NOT NULL,
    updated_at INTEGER NOT NULL
);
