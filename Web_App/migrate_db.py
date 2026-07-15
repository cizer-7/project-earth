import sqlite3
from pathlib import Path

import os
BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
DB_PATH = BASE_DIR / "project_earth.db"

def migrate():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    print("🚀 Starting database migration...")
    
    # 1. Rename table if it exists as 'videos'
    try:
        c.execute("ALTER TABLE videos RENAME TO sources")
        print("✅ Renamed 'videos' to 'sources'")
    except sqlite3.OperationalError as e:
        if "no such table: videos" in str(e):
            print("ℹ️ Table 'videos' not found, assuming already renamed or fresh start.")
        else:
            print(f"⚠️  Error renaming table: {e}")

    # 2. Add source_type column
    try:
        c.execute("ALTER TABLE sources ADD COLUMN source_type TEXT DEFAULT 'youtube'")
        print("✅ Added column 'source_type'")
    except sqlite3.OperationalError:
        print("ℹ️ Column 'source_type' already exists.")

    # 3. Add source_feed column
    try:
        c.execute("ALTER TABLE sources ADD COLUMN source_feed TEXT")
        print("✅ Added column 'source_feed'")
    except sqlite3.OperationalError:
        print("ℹ️ Column 'source_feed' already exists.")

    # 4. Add duration column if missing (needed for podcasts)
    try:
        c.execute("ALTER TABLE sources ADD COLUMN duration TEXT")
        print("✅ Added column 'duration'")
    except sqlite3.OperationalError:
        print("ℹ️ Column 'duration' already exists.")

    conn.commit()
    conn.close()
    print("✅ Migration complete.")

if __name__ == "__main__":
    migrate()
