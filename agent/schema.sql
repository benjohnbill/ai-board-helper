PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY,
    seed_key TEXT UNIQUE,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    body TEXT NOT NULL CHECK (length(trim(body)) > 0),
    author TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]' CHECK (json_type(tags) = 'array'),
    created_at TEXT NOT NULL,
    indexed_with TEXT
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    body TEXT NOT NULL CHECK (length(trim(body)) > 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS comments_post ON comments(post_id);
CREATE TABLE IF NOT EXISTS chunks (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL CHECK (length(embedding) = 384 * 4),
    PRIMARY KEY (post_id, position)
);
CREATE TRIGGER IF NOT EXISTS post_changed AFTER UPDATE OF title, body, tags ON posts
BEGIN
    UPDATE posts SET indexed_with = NULL WHERE id = NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS comment_added AFTER INSERT ON comments BEGIN
    UPDATE posts SET indexed_with = NULL WHERE id = NEW.post_id;
END;
CREATE TRIGGER IF NOT EXISTS comment_changed AFTER UPDATE OF post_id, body ON comments BEGIN
    UPDATE posts SET indexed_with = NULL WHERE id IN (OLD.post_id, NEW.post_id);
END;
CREATE TRIGGER IF NOT EXISTS comment_removed AFTER DELETE ON comments BEGIN
    UPDATE posts SET indexed_with = NULL WHERE id = OLD.post_id;
END;

CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    intent TEXT NOT NULL,
    status TEXT NOT NULL,
    steps TEXT NOT NULL
);
