#!/usr/bin/env python3
import os
import sys
import json
import sqlite3
import argparse
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "project_earth.db"
AUDIO_DIR = BASE_DIR / "temp_audio"
WEB_APP_DIR = BASE_DIR / "Web_App"
VENV_PYTHON = BASE_DIR / "venv" / "bin" / "python3"

def log(msg):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {msg}", flush=True)

def extract_and_clean_prompt(prompt_content):
    # Find the transcript in the prompt
    # The transcript starts after "TRANSCRIPT:\n" and ends at the next "\n---"
    transcript_start = prompt_content.find("TRANSCRIPT:\n")
    if transcript_start == -1:
        return prompt_content, ""
        
    transcript_start += len("TRANSCRIPT:\n")
    transcript_end = prompt_content.find("\n---", transcript_start)
    if transcript_end == -1:
        return prompt_content, ""
        
    transcript = prompt_content[transcript_start:transcript_end].strip()
    
    # Now, find the second occurrence of the transcript in the prompt
    # which is under "## 📝 Full Transcript\n" and ends before "\n---\n## 🎯 RADAR CLAIMS (JSON)"
    full_transcript_header = "## 📝 Full Transcript\n"
    header_idx = prompt_content.find(full_transcript_header, transcript_end)
    if header_idx == -1:
        full_transcript_header = "## 📝 Full Transcript:\n"
        header_idx = prompt_content.find(full_transcript_header, transcript_end)
        
    if header_idx != -1:
        radar_claims_header = "\n---\n## 🎯 RADAR CLAIMS (JSON)"
        radar_idx = prompt_content.find(radar_claims_header, header_idx)
        if radar_idx != -1:
            # Remove the whole section from prompt_content
            clean_prompt = prompt_content[:header_idx] + "\n---\n" + prompt_content[radar_idx + len(radar_claims_header) - len("## 🎯 RADAR CLAIMS (JSON)"):]
            return clean_prompt, transcript
            
    return prompt_content, transcript

def process_source(source, model_name="llama3.1:8b", test_mode=False):
    source_id = source["id"]
    speaker = source["speaker"]
    title = source["title"]
    
    log(f"🧠 Starting cognitive processing for: {title} ({speaker}) [ID: {source_id}]")
    
    prompt_file = AUDIO_DIR / f"{source_id}_prompt.txt"
    if not prompt_file.exists():
        log(f"   ⚠️ Prompt file missing at {prompt_file}, skipping.")
        return False
        
    analysis_file = WEB_APP_DIR / f"{source_id}_analysis.md"
    
    # Read prompt content
    try:
        prompt_content = prompt_file.read_text(encoding="utf-8")
    except Exception as e:
        log(f"   ❌ Failed to read prompt file: {e}")
        return False
        
    # Preprocess prompt to remove duplicate transcript to save context and speed up generation
    clean_prompt, transcript = extract_and_clean_prompt(prompt_content)
    
    # Compress with Headroom if prompt exceeds Ollama's context
    try:
        sys.path.insert(0, str(WEB_APP_DIR))
        from compressor import compress_transcript
        clean_prompt, stats = compress_transcript(clean_prompt, min_length=28000)
        if stats["ratio"] > 0:
            log(f"   📦 Compressed prompt: {stats['original']:,} → {stats['compressed']:,} chars ({stats['ratio']}% reduction)")
    except Exception:
        pass
    
    # Query Ollama
    log(f"   📡 Querying local Ollama model '{model_name}' (context=32768)...")
    url = "http://localhost:11434/api/generate"
    data = {
        "model": model_name,
        "prompt": clean_prompt,
        "stream": False,
        "options": {
            "num_ctx": 32768
        }
    }
    
    headers = {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
    
    try:
        with urllib.request.urlopen(req, timeout=900) as response:
            res_body = response.read().decode("utf-8")
            res_json = json.loads(res_body)
            analysis_text = res_json.get("response", "").strip()
    except urllib.error.URLError as e:
        log(f"   ❌ Ollama API connection error: {e}")
        return False
    except Exception as e:
        log(f"   ❌ Unexpected error during Ollama query: {e}")
        return False
        
    if not analysis_text:
        log("   ❌ Received empty response from Ollama")
        return False
        
    # Re-inject the full transcript into the note before saving
    if transcript:
        if "## 📝 Full Transcript" not in analysis_text:
            radar_header = "## 🎯 RADAR CLAIMS (JSON)"
            if radar_header in analysis_text:
                analysis_text = analysis_text.replace(radar_header, f"## 📝 Full Transcript\n{transcript}\n\n---\n{radar_header}")
            else:
                analysis_text += f"\n\n## 📝 Full Transcript\n{transcript}"
                
    log(f"   ✍️ Saving analysis to {analysis_file}")
    try:
        analysis_file.write_text(analysis_text, encoding="utf-8")
    except Exception as e:
        log(f"   ❌ Failed to write analysis file: {e}")
        return False
        
    if test_mode:
        log("   🔬 Test mode enabled. Skipping finalization.")
        return True
        
    # Finalize note
    log("   🚀 Finalizing note (saving to Obsidian, Notion, and indexing)...")
    try:
        cmd = [str(VENV_PYTHON), str(WEB_APP_DIR / "finalize_note.py"), source_id, str(analysis_file)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            log(f"   ✅ Successfully finalized note for {source_id}!")
            # Clean up analysis file
            analysis_file.unlink(missing_ok=True)
            return True
        else:
            log(f"   ❌ Finalization command failed:\n{result.stderr}")
            return False
    except Exception as e:
        log(f"   ❌ Finalization error: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Automated Cognitive Analysis via Ollama")
    parser.add_argument("--model", default="llama3.1:8b", help="Ollama model name to use")
    parser.add_argument("--single", help="Process only this specific source ID")
    parser.add_argument("--limit", type=int, help="Limit number of sources to process")
    parser.add_argument("--test", action="store_true", help="Test mode: generate analysis file but do not finalize or update DB")
    args = parser.parse_args()
    
    if not DB_PATH.exists():
        log(f"❌ Database not found at {DB_PATH}")
        sys.exit(1)
        
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    if args.single:
        sources = conn.execute("SELECT * FROM sources WHERE id = ?", (args.single,)).fetchall()
    else:
        query = "SELECT * FROM sources WHERE status = 'pending_analysis'"
        if args.limit:
            query += f" LIMIT {args.limit}"
        sources = conn.execute(query).fetchall()
        
    conn.close()
    
    if not sources:
        log("No sources found with status 'pending_analysis'.")
        return
        
    log(f"📅 Found {len(sources)} sources to process.")
    
    success_count = 0
    for idx, source in enumerate(sources):
        log(f"\n--- [{idx+1}/{len(sources)}] ---")
        success = process_source(source, model_name=args.model, test_mode=args.test)
        if success:
            success_count += 1
            
    log(f"\n🏁 Completed. Processed: {success_count}/{len(sources)} successfully.")

if __name__ == "__main__":
    main()
