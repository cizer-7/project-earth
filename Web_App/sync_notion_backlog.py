
import sqlite3
import os
import json
import re
from pathlib import Path
from finalize_note import save_to_notion, DB_PATH, OBSIDIAN_INTERVIEWS

# Pre-index note files by searching for video IDs once
print("📂 Indexing Interviews folder...")
note_index = {}
for f in OBSIDIAN_INTERVIEWS.glob("*.md"):
    try:
        content = f.read_text(encoding="utf-8")
        # Extract video ID from source: link (supports watch?v= and youtu.be/)
        match = re.search(r"source: https://(?:www\.youtube\.com/watch\?v=|youtu\.be/)([a-zA-Z0-9_-]{11})", content)
        if match:
            note_index[match.group(1)] = f
    except:
        continue
print(f"✅ Indexed {len(note_index)} notes.")

def sync_backlog():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # Filter out videos that already have a notion_url
    videos = conn.execute("SELECT * FROM videos WHERE status = 'done' AND (notion_url IS NULL OR notion_url NOT LIKE 'http%')").fetchall()
    
    print(f"🔄 Syncing {len(videos)} videos to Notion Database...")
    
    for i, video in enumerate(videos):
        video_dict = dict(video)
        note_path = video_dict.get("note_path")
        
        if not note_path or not Path(note_path).exists():
            found_path = note_index.get(video_dict['id'])
            if found_path:
                note_path = str(found_path)
            else:
                print(f"   ⚠️ Could not find note for {video_dict['id']}")
                continue
            
        print(f"[{i+1}/{len(videos)}] Syncing: {video_dict['speaker']} - {video_dict['title'][:50]}...")
        
        try:
            content = Path(note_path).read_text(encoding="utf-8")
            notion_url = save_to_notion(video_dict, content)
            
            if notion_url:
                conn.execute("UPDATE videos SET notion_url = ? WHERE id = ?", (notion_url, video_dict['id']))
                conn.commit()
                print(f"   ✅ Success: {notion_url}")
            else:
                print(f"   ❌ Failed to get Notion URL")
        except Exception as e:
            print(f"   ❌ Error syncing {video_dict['id']}: {e}")
            
    conn.close()
    print("\n✅ Backlog sync complete.")

if __name__ == "__main__":
    sync_backlog()
