import sqlite3
import os
import subprocess
from pathlib import Path
from datetime import datetime
import json
import threading

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "project_earth.db"
AUDIO_DIR = BASE_DIR / "temp_audio"
WEB_APP_DIR = BASE_DIR / "Web_App"
SCRATCH_DIR = BASE_DIR / "scratch"

def log(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {msg}")

def run_analysis_batch():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    sources = conn.execute("SELECT * FROM sources WHERE status = 'pending_analysis'").fetchall()
    conn.close()

    if not sources:
        log("No sources pending analysis.")
        return

    log(f"🚀 Starting batch analysis for {len(sources)} sources...")

    for source in sources:
        source_id = source['id']
        prompt_file = AUDIO_DIR / f"{source_id}_prompt.txt"
        
        if not prompt_file.exists():
            log(f"   ⚠️ Prompt file missing for {source_id}, skipping.")
            continue

        log(f"   🧠 Processing {source_id} ({source['speaker']})...")
        
        # Search for analysis file in Web_App or scratch
        analysis_path = WEB_APP_DIR / f"{source_id}_analysis.md"
        if not analysis_path.exists():
            analysis_path = SCRATCH_DIR / f"{source_id}_analysis.md"
        
        if not analysis_path.exists():
            log(f"   ⏳ Analysis file not found for {source_id} in Web_App or scratch. Skipping.")
            continue

        # Finalize the note
        try:
            log(f"   📡 Finalizing note for {source_id}...")
            venv_python = BASE_DIR / "venv" / "bin" / "python3"
            cmd = [str(venv_python), str(WEB_APP_DIR / "finalize_note.py"), source_id, str(analysis_path)]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode == 0:
                log(f"   ✅ Successfully finalized {source_id}")
            else:
                log(f"   ❌ Finalization failed for {source_id}: {result.stderr}")
        except Exception as e:
            log(f"   ❌ Error processing {source_id}: {e}")

    log("🏁 Batch analysis complete.")

if __name__ == "__main__":
    run_analysis_batch()
