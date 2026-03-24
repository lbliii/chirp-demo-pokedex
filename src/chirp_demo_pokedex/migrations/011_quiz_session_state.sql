-- Persist the player's last session score and streak so they can resume after re-login.
ALTER TABLE quiz_score ADD COLUMN last_session_score INTEGER NOT NULL DEFAULT 0;
ALTER TABLE quiz_score ADD COLUMN last_session_streak INTEGER NOT NULL DEFAULT 0;
