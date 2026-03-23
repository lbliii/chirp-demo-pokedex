CREATE TABLE quiz_score (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL UNIQUE REFERENCES users(id),
    best_score     INTEGER NOT NULL DEFAULT 0,
    best_streak    INTEGER NOT NULL DEFAULT 0,
    games_played   INTEGER NOT NULL DEFAULT 0,
    total_correct  INTEGER NOT NULL DEFAULT 0,
    total_answered INTEGER NOT NULL DEFAULT 0,
    recent_json    TEXT NOT NULL DEFAULT '[]',
    updated_at     INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_quiz_score_best ON quiz_score (best_score DESC);
