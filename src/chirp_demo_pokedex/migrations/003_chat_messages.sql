CREATE TABLE chat_message (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at INTEGER NOT NULL,
    nick       TEXT    NOT NULL,
    body       TEXT    NOT NULL
);

CREATE INDEX idx_chat_message_created ON chat_message (created_at);
