
import sqlite3
import os
import json
from pathlib import Path
from datetime import datetime
import re
from rag_engine import get_engine

BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
DB_PATH = BASE_DIR / "project_earth.db"
OBSIDIAN_INTERVIEWS = BASE_DIR / "Interviews"
CONFIG_PATH = BASE_DIR / "Web_App/notion_config.json"

def get_notion_config():
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text())
    return {}

def save_to_obsidian(video, content):
    OBSIDIAN_INTERVIEWS.mkdir(parents=True, exist_ok=True)
    date_str = video.get("upload_date", datetime.now().strftime("%Y%m%d"))
    try:
        date_prefix = datetime.strptime(date_str, "%Y%m%d").strftime("%Y-%m-%d")
    except:
        date_prefix = datetime.now().strftime("%Y-%m-%d")

    safe_title = re.sub(r'[\\/*?:"<>|]', "", video["title"])[:60]
    filename = f"{date_prefix} – {video['speaker']} – {safe_title}.md"
    filepath = OBSIDIAN_INTERVIEWS / filename
    filepath.write_text(content, encoding="utf-8")
    return filepath

def save_to_notion(video, content):
    notion_token = os.environ.get("NOTION_TOKEN")
    if not notion_token:
        print("⚠️ NOTION_TOKEN not set")
        return
    
    config = get_notion_config()
    database_id = config.get("DATABASE_ID")
    if not database_id:
        print("⚠️ DATABASE_ID not found in config")
        return

    try:
        from notion_client import Client
        notion = Client(auth=notion_token)
        
        # Parse YAML frontmatter and summary
        tags = []
        summary = ""
        date_val = datetime.now().strftime("%Y-%m-%d")
        
        # Extract date from upload_date if possible
        if video.get("upload_date"):
            try:
                date_val = datetime.strptime(video["upload_date"], "%Y%m%d").strftime("%Y-%m-%d")
            except:
                pass

        if content.startswith("---"):
            fm_match = re.search(r"^---(.*?)---", content, re.DOTALL)
            if fm_match:
                fm_text = fm_match.group(1)
                for line in fm_text.split("\n"):
                    if ":" in line:
                        k, v = line.split(":", 1)
                        k = k.strip().lower()
                        v = v.strip().strip('"').strip("'")
                        if k == "tags":
                            tags = [t.strip().strip('"').strip("'") for t in v.strip("[]").split(",") if t.strip()]
                        elif k == "date" and not video.get("upload_date"):
                            date_val = v

        summary_match = re.search(r"## 🎙️ Executive Summary\s*\n(.*?)\n##", content, re.DOTALL)
        if summary_match:
            summary = summary_match.group(1).strip()[:2000] # Notion limit

        # Notion blocks
        def chunk_text(text, size=1900):
            return [text[i:i+size] for i in range(0, len(text), size)]

        blocks = []
        for chunk in chunk_text(content)[:95]:
            blocks.append({
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [{"type": "text", "text": {"content": chunk}}]
                }
            })

        # Create database page
        properties = {
            "Title": {"title": [{"text": {"content": f"{video['speaker']} – {video['title'][:80]}"}}]},
            "Speaker": {"select": {"name": video["speaker"]}},
            "Channel": {"select": {"name": video["channel"] or "Manual"}},
            "YouTube URL": {"url": video["url"]},
            "Date": {"date": {"start": date_val}},
            "Status": {"select": {"name": "done"}},
            "Tags": {"multi_select": [{"name": t[:100]} for t in tags[:15]]},
            "Executive Summary": {"rich_text": [{"text": {"content": summary[:2000]}}]}
        }

        response = notion.pages.create(
            parent={"database_id": database_id},
            properties=properties,
            children=blocks[:50],
        )
        return response.get("url")
    except Exception as e:
        print(f"⚠️ Notion error: {e}")
        return None

def finalize_video(video_id, content):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    video = conn.execute("SELECT * FROM sources WHERE id = ?", (video_id,)).fetchone()
    if not video:
        print(f"❌ Video {video_id} not found")
        return

    video_dict = dict(video)
    obsidian_path = save_to_obsidian(video_dict, content)
    notion_url = save_to_notion(video_dict, content)

    conn.execute("UPDATE sources SET status = 'done', note_path = ?, notion_url = ? WHERE id = ?", 
                 (str(obsidian_path), notion_url, video_id))
    conn.commit()
    conn.close()

    # Index for semantic search
    try:
        engine = get_engine()
        engine.index_note(obsidian_path.name, content, {
            "speaker": video_dict["speaker"],
            "title": video_dict["title"],
            "filename": obsidian_path.name
        })
        print(f"🕸️ Indexed {video_id} for semantic search")
    except Exception as e:
        print(f"⚠️ RAG Indexing error: {e}")

    # Auto-sync claims and timeline from the newly created note
    try:
        from radar import sync_claims_from_notes
        new_claims = sync_claims_from_notes()
        print(f"📡 Synced {new_claims} claims to Radar")
    except Exception as e:
        print(f"⚠️ Claims sync error: {e}")

    try:
        from timeline_manager import sync_timeline_from_notes
        new_events = sync_timeline_from_notes()
        print(f"⏳ Synced {new_events} events to Timeline")
    except Exception as e:
        print(f"⚠️ Timeline sync error: {e}")

    print(f"✅ Finalized {video_id}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("Usage: python3 finalize_note.py <video_id> <content_file>")
        sys.exit(1)
    
    vid = sys.argv[1]
    content_path = sys.argv[2]
    with open(content_path, 'r') as f:
        cont = f.read()
    finalize_video(vid, cont)
