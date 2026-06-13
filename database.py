import sqlite3
from contextlib import closing

DB_PATH = "bot.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with closing(get_connection()) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER UNIQUE NOT NULL,
                title TEXT,
                username TEXT,
                interval_minutes INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 0,
                last_sent_index INTEGER DEFAULT -1,
                owner_id INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER NOT NULL,
                content_type TEXT NOT NULL,
                text_content TEXT,
                file_id TEXT,
                position INTEGER NOT NULL,
                FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
            )
            """
        )
        conn.commit()


# ---------------------- Channels ----------------------

def add_channel(chat_id: int, title: str, username: str, owner_id: int) -> int:
    with closing(get_connection()) as conn:
        cur = conn.execute(
            "SELECT id FROM channels WHERE chat_id = ? AND owner_id = ?",
            (chat_id, owner_id),
        )
        row = cur.fetchone()
        if row:
            conn.execute(
                "UPDATE channels SET title = ?, username = ? WHERE id = ?",
                (title, username, row["id"]),
            )
            conn.commit()
            return row["id"]

        cur = conn.execute(
            "INSERT INTO channels (chat_id, title, username, owner_id) VALUES (?, ?, ?, ?)",
            (chat_id, title, username, owner_id),
        )
        conn.commit()
        return cur.lastrowid


def get_channels(owner_id: int):
    with closing(get_connection()) as conn:
        cur = conn.execute(
            "SELECT * FROM channels WHERE owner_id = ? ORDER BY id DESC",
            (owner_id,),
        )
        return cur.fetchall()


def get_channel(channel_id: int):
    with closing(get_connection()) as conn:
        cur = conn.execute("SELECT * FROM channels WHERE id = ?", (channel_id,))
        return cur.fetchone()


def get_all_enabled_channels():
    with closing(get_connection()) as conn:
        cur = conn.execute("SELECT * FROM channels WHERE enabled = 1")
        return cur.fetchall()


def delete_channel(channel_id: int):
    with closing(get_connection()) as conn:
        conn.execute("DELETE FROM messages WHERE channel_id = ?", (channel_id,))
        conn.execute("DELETE FROM channels WHERE id = ?", (channel_id,))
        conn.commit()


def set_interval(channel_id: int, minutes: int):
    with closing(get_connection()) as conn:
        conn.execute(
            "UPDATE channels SET interval_minutes = ? WHERE id = ?",
            (minutes, channel_id),
        )
        conn.commit()


def set_enabled(channel_id: int, enabled: bool):
    with closing(get_connection()) as conn:
        conn.execute(
            "UPDATE channels SET enabled = ? WHERE id = ?",
            (1 if enabled else 0, channel_id),
        )
        conn.commit()


def update_last_sent_index(channel_id: int, index: int):
    with closing(get_connection()) as conn:
        conn.execute(
            "UPDATE channels SET last_sent_index = ? WHERE id = ?",
            (index, channel_id),
        )
        conn.commit()


# ---------------------- Messages ----------------------

def add_message(channel_id: int, content_type: str, text_content: str, file_id: str):
    with closing(get_connection()) as conn:
        cur = conn.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 AS pos FROM messages WHERE channel_id = ?",
            (channel_id,),
        )
        pos = cur.fetchone()["pos"]
        conn.execute(
            """
            INSERT INTO messages (channel_id, content_type, text_content, file_id, position)
            VALUES (?, ?, ?, ?, ?)
            """,
            (channel_id, content_type, text_content, file_id, pos),
        )
        conn.commit()


def get_messages(channel_id: int):
    with closing(get_connection()) as conn:
        cur = conn.execute(
            "SELECT * FROM messages WHERE channel_id = ? ORDER BY position ASC",
            (channel_id,),
        )
        return cur.fetchall()


def get_message_count(channel_id: int) -> int:
    with closing(get_connection()) as conn:
        cur = conn.execute(
            "SELECT COUNT(*) AS cnt FROM messages WHERE channel_id = ?",
            (channel_id,),
        )
        return cur.fetchone()["cnt"]


def delete_message(message_id: int, channel_id: int):
    with closing(get_connection()) as conn:
        conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        # Re-number positions to keep them sequential
        cur = conn.execute(
            "SELECT id FROM messages WHERE channel_id = ? ORDER BY position ASC",
            (channel_id,),
        )
        for new_pos, row in enumerate(cur.fetchall()):
            conn.execute(
                "UPDATE messages SET position = ? WHERE id = ?",
                (new_pos, row["id"]),
            )
        conn.commit()


def get_next_message(channel_id: int):
    """Return the next message to send (round-robin) and advance the pointer."""
    with closing(get_connection()) as conn:
        cur = conn.execute(
            "SELECT * FROM messages WHERE channel_id = ? ORDER BY position ASC",
            (channel_id,),
        )
        msgs = cur.fetchall()
        if not msgs:
            return None

        cur = conn.execute(
            "SELECT last_sent_index FROM channels WHERE id = ?", (channel_id,)
        )
        last_index = cur.fetchone()["last_sent_index"]

        next_index = (last_index + 1) % len(msgs)
        conn.execute(
            "UPDATE channels SET last_sent_index = ? WHERE id = ?",
            (next_index, channel_id),
        )
        conn.commit()
        return msgs[next_index]
