CREATE TABLE professor_turn (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    question   TEXT    NOT NULL,
    answer     TEXT    NOT NULL
);

CREATE INDEX idx_professor_turn_user_created ON professor_turn (user_id, created_at DESC);
