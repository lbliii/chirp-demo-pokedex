ALTER TABLE chat_message ADD COLUMN user_id INTEGER REFERENCES users (id);

CREATE INDEX idx_chat_message_user ON chat_message (user_id);
