BEGIN;
CREATE TABLE IF NOT EXISTS users (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 username text NOT NULL UNIQUE CHECK (length(username) BETWEEN 3 AND 64),
 display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 80),
 password_hash text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS chats (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 title text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
 kind text NOT NULL CHECK (kind IN ('group','direct')),
 created_by bigint REFERENCES users(id) ON DELETE SET NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS memberships (
 chat_id bigint REFERENCES chats(id) ON DELETE CASCADE,
 user_id bigint REFERENCES users(id) ON DELETE CASCADE,
 role text NOT NULL CHECK (role IN ('admin','member')),
 PRIMARY KEY(chat_id,user_id)
);
CREATE TABLE IF NOT EXISTS invitations (
 token_hash bytea PRIMARY KEY,
 chat_id bigint NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
 created_by bigint REFERENCES users(id) ON DELETE CASCADE,
 expires_at timestamptz NOT NULL,
 used_at timestamptz
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash bytea PRIMARY KEY,
 user_id bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 chat_id bigint NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
 sender_id bigint REFERENCES users(id) ON DELETE SET NULL,
 body text CHECK (length(body) <= 4000),
 photo bytea CHECK (octet_length(photo) <= 2097152),
 photo_type text CHECK (photo_type IN ('image/jpeg','image/png','image/webp')),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK ((photo IS NULL) = (photo_type IS NULL)),
 CHECK (coalesce(length(body),0)>0 OR photo IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS messages_chat_cursor ON messages(chat_id,id);
CREATE INDEX IF NOT EXISTS memberships_user ON memberships(user_id);
COMMIT;
