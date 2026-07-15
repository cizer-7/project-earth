"""
Database schema and helpers for the Content Monetization Engine.
"""
import sqlite3
from pathlib import Path

import os
DB_PATH = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent.parent)) / "project_earth.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_content_tables():
    """Create content engine tables if they don't exist."""
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS video_candidates (
            id TEXT PRIMARY KEY,
            hook_text TEXT NOT NULL,
            speaker TEXT,
            source_note TEXT,
            hook_type TEXT,
            viral_score INTEGER DEFAULT 0,
            script_text TEXT,
            script_format TEXT,
            language TEXT DEFAULT 'en',
            audio_path TEXT,
            video_path TEXT,
            thumbnail_path TEXT,
            subtitle_path TEXT,
            status TEXT DEFAULT 'candidate',
            title TEXT,
            description TEXT,
            hashtags TEXT,
            created_at TEXT,
            rendered_at TEXT
        )
    """)
    conn.commit()
    conn.close()

# Auto-initialize on import
init_content_tables()
