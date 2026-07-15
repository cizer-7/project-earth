import sys
from pathlib import Path
from rag_engine import get_engine
import re

import os
BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
INTERVIEWS_DIR = BASE_DIR / "Interviews"

def index_all():
    print("🚀 Starting batch indexing of Intelligence Vault...")
    engine = get_engine()
    
    notes = list(INTERVIEWS_DIR.glob("*.md"))
    total = len(notes)
    print(f"📂 Found {total} notes.")
    
    for i, note_path in enumerate(notes):
        print(f"[{i+1}/{total}] Indexing: {note_path.name}")
        content = note_path.read_text(errors="ignore")
        
        # Simple extraction of speaker and title from frontmatter
        speaker = "Unknown"
        title = note_path.stem
        
        # Try to parse frontmatter for better metadata
        fm_match = re.search(r"^---(.*?)---", content, re.DOTALL)
        if fm_match:
            fm_text = fm_match.group(1)
            for line in fm_text.split("\n"):
                if "speaker:" in line.lower():
                    speaker = line.split(":", 1)[1].strip().strip('"').strip("'")
                if "title:" in line.lower():
                    title = line.split(":", 1)[1].strip().strip('"').strip("'")
        
        metadata = {
            "filename": note_path.name,
            "speaker": speaker,
            "title": title
        }
        
        engine.index_note(note_path.name, content, metadata)
        
    print("✅ Indexing complete.")

if __name__ == "__main__":
    index_all()
