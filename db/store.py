"""SQLite token storage for CrossPost Bot.

Stores per-user OAuth tokens for each platform.
"""

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS tokens (
    user_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    token_data TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, platform),
    FOREIGN KEY (user_id) REFERENCES users(user_id)
);
"""


class TokenStore:
    """Thread-safe SQLite store for OAuth tokens."""

    def __init__(self, db_path: str = "~/.crosspost-bot.db"):
        self.db_path = os.path.expanduser(db_path)
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        conn = self._get_conn()
        conn.executescript(DB_SCHEMA)
        conn.commit()
        conn.close()

    def ensure_user(self, user_id: int, username: str = "", first_name: str = ""):
        """Create or update a user record."""
        conn = self._get_conn()
        conn.execute(
            """INSERT INTO users (user_id, username, first_name)
               VALUES (?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 username = COALESCE(NULLIF(?, ''), username),
                 first_name = COALESCE(NULLIF(?, ''), first_name),
                 updated_at = datetime('now')""",
            (user_id, username, first_name, username, first_name),
        )
        conn.commit()
        conn.close()

    def save_token(self, user_id: int, platform: str, token_data: Dict[str, Any]):
        """Save OAuth token for a user+platform."""
        conn = self._get_conn()
        conn.execute(
            """INSERT INTO tokens (user_id, platform, token_data)
               VALUES (?, ?, ?)
               ON CONFLICT(user_id, platform) DO UPDATE SET
                 token_data = excluded.token_data,
                 updated_at = datetime('now')""",
            (user_id, platform, json.dumps(token_data)),
        )
        conn.commit()
        conn.close()

    def get_token(self, user_id: int, platform: str) -> Optional[Dict[str, Any]]:
        """Get OAuth token for a user+platform."""
        conn = self._get_conn()
        row = conn.execute(
            "SELECT token_data FROM tokens WHERE user_id = ? AND platform = ?",
            (user_id, platform),
        ).fetchone()
        conn.close()
        if row:
            return json.loads(row["token_data"])
        return None

    def delete_token(self, user_id: int, platform: str) -> bool:
        """Delete a token. Returns True if existed."""
        conn = self._get_conn()
        cur = conn.execute(
            "DELETE FROM tokens WHERE user_id = ? AND platform = ?",
            (user_id, platform),
        )
        deleted = cur.rowcount > 0
        conn.commit()
        conn.close()
        return deleted

    def get_connected_platforms(self, user_id: int) -> List[str]:
        """List platforms this user has tokens for."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT platform FROM tokens WHERE user_id = ? ORDER BY platform",
            (user_id,),
        ).fetchall()
        conn.close()
        return [row["platform"] for row in rows]

    def get_all_platforms(self, user_id: int) -> Dict[str, bool]:
        """Return dict of platform -> connected status."""
        connected = set(self.get_connected_platforms(user_id))
        all_platforms = ["x", "facebook", "instagram", "tiktok"]
        return {p: p in connected for p in all_platforms}