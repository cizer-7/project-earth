import os
import sqlite3
import json
import re
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
DB_PATH = BASE_DIR / "project_earth.db"
OBSIDIAN_INTERVIEWS = BASE_DIR / "Interviews"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def parse_date(date_str):
    """Attempt to parse various date formats into a sortable timestamp."""
    # Basic YYYY-MM-DD
    match = re.search(r'(\d{4})-(\d{2})-(\d{2})', date_str)
    if match: return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    
    # YYYY
    match = re.search(r'(\d{4})', date_str)
    if match: return f"{match.group(1)}-01-01"
    
    return "0000-00-00" # Unknown/Unsortable

def sync_timeline_from_notes():
    """Scan notes for timeline JSON and populate the database."""
    conn = get_db()
    notes = list(OBSIDIAN_INTERVIEWS.glob("*.md"))
    new_events = 0

    for note_path in notes:
        content = note_path.read_text(errors="ignore")
        match = re.search(r'## ⏳ TIMELINE EVENTS \(JSON\)\s+.*?```json\s+(.*?)```', content, re.DOTALL)
        if not match: continue
        
        try:
            events_data = json.loads(match.group(1))
            speaker = ""
            fm_match = re.search(r'^---.*?speaker:\s+"?\[\[(.*?)\]\]"?.*?---', content, re.DOTALL)
            if fm_match: speaker = fm_match.group(1)

            for ev in events_data:
                # Merge logic: if an event with same description and date exists, append speaker/source
                # For now, we'll just insert and handle merging in a separate step or via stable IDs
                event_id = f"ev_{hash(ev['event'] + ev['date'])}"[:50]
                
                # Check if exists
                existing = conn.execute("SELECT * FROM timeline_events WHERE id = ?", (event_id,)).fetchone()
                
                if existing:
                    sources = json.loads(existing['source_notes'])
                    speakers = json.loads(existing['speakers'])
                    if note_path.name not in sources: sources.append(note_path.name)
                    if speaker and speaker not in speakers: speakers.append(speaker)
                    conn.execute("UPDATE timeline_events SET source_notes = ?, speakers = ? WHERE id = ?", 
                               (json.dumps(sources), json.dumps(speakers), event_id))
                else:
                    timestamp = parse_date(ev['date'])
                    conn.execute("""
                        INSERT INTO timeline_events (id, date_str, date_timestamp, description, category, source_notes, speakers, significance, detected_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (event_id, ev['date'], timestamp, ev['event'], ev['category'], json.dumps([note_path.name]), json.dumps([speaker] if speaker else []), ev.get('significance', 5), datetime.now().isoformat()))
                    new_events += 1
        except Exception as e:
            print(f"Error parsing timeline in {note_path.name}: {e}")

    conn.commit()
    conn.close()
    return new_events

def get_timeline_json():
    conn = get_db()
    events = conn.execute("SELECT * FROM timeline_events ORDER BY date_timestamp ASC").fetchall()
    conn.close()
    return [dict(e) for e in events]
