#!/usr/bin/env python3
"""
Project Earth — Web Dashboard
Flask backend serving the management interface on port 5515
"""

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import json
import os
import subprocess
import threading
from pathlib import Path
from datetime import datetime
import sqlite3
def get_engine():
    from rag_engine import get_engine as _get_engine
    return _get_engine()

app = Flask(__name__, static_folder=".", static_url_path="")
CORS(app)
UPLOAD_DIR = Path("/tmp/project_earth_uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# ── CONFIG ──────────────────────────────────────────────────────────────────
BASE_DIR = Path(os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent))
WEB_APP_DIR = BASE_DIR / "Web_App"
import sys
sys.path.insert(0, str(BASE_DIR))
OBSIDIAN_INTERVIEWS = BASE_DIR / "Interviews"
AUDIO_DIR = BASE_DIR / "temp_audio"
DB_PATH = BASE_DIR / "project_earth.db"
VENV_PYTHON = BASE_DIR / "venv/bin/python3"
SPEAKERS = [
    "Jacques Vallée", "Chris Bledsoe", "David Grusch", "John Kiriakou",
    "Pamela Downes", "Gary Nolan", "Jesse Michels", "Matt LaCroix",
    "Ben van Kerkwyk", "AJ Gentile", "Jay Anderson", "Danny Jones",
    "Alex Ferrari", "Gregg Braden", "Roger Leir", "Robert Bigelow",
    "Diana Pasulka", "Tim Alberino", "Billy Carson", "Chris Ramsay",
    "Jake Barber", "Jack Black", "Michael Herrera", "Matthew Sullivan",
    "Jeremy Corbell", "Hal Puthoff",
]

pipeline_status = {"running": False, "log": [], "last_run": None}

import queue
class SourceManager:
    def __init__(self):
        self.queue = queue.Queue()
        self.worker_thread = threading.Thread(target=self._worker, daemon=True)
        self.worker_thread.start()
        self.current_source_id = None

    def add(self, source_id, url, speaker, source_type='youtube'):
        self.queue.put((source_id, url, speaker, source_type))
        update_source_status(source_id, "queued")
        log(f"📋 Queued for processing: {source_id}")

    def _worker(self):
        while True:
            source_id, url, speaker, source_type = self.queue.get()
            self.current_source_id = source_id
            try:
                process_source_task(source_id, url, speaker, source_type)
            except Exception as e:
                log(f"❌ Worker error on {source_id}: {e}")
                update_source_status(source_id, "error")
            finally:
                self.current_source_id = None
                self.queue.task_done()

source_manager = SourceManager()

# ── DATABASE ─────────────────────────────────────────────────────────────────
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS sources (
            id TEXT PRIMARY KEY,
            title TEXT,
            url TEXT,
            channel TEXT,
            speaker TEXT,
            upload_date TEXT,
            status TEXT DEFAULT 'pending',
            transcript_path TEXT,
            note_path TEXT,
            notion_url TEXT,
            added_at TEXT,
            manual INTEGER DEFAULT 0,
            progress INTEGER DEFAULT 0,
            source_type TEXT DEFAULT 'youtube',
            source_feed TEXT,
            duration TEXT
        )
    """)
    # Migrations
    try: c.execute("ALTER TABLE sources ADD COLUMN source_type TEXT DEFAULT 'youtube'")
    except: pass
    try: c.execute("ALTER TABLE sources ADD COLUMN source_feed TEXT")
    except: pass
    try: c.execute("ALTER TABLE sources ADD COLUMN duration TEXT")
    except: pass

    c.execute("""
        CREATE TABLE IF NOT EXISTS speakers (
            name TEXT PRIMARY KEY,
            active INTEGER DEFAULT 1,
            custom_urls TEXT DEFAULT '[]',
            rss_feeds TEXT DEFAULT '[]',
            last_checked TEXT,
            verified_claims INTEGER DEFAULT 0,
            debunked_claims INTEGER DEFAULT 0,
            unverified_claims INTEGER DEFAULT 0,
            credibility_score REAL DEFAULT 0.0,
            analyst_notes TEXT
        )
    """)
    try: c.execute("ALTER TABLE speakers ADD COLUMN verified_claims INTEGER DEFAULT 0")
    except: pass
    try: c.execute("ALTER TABLE speakers ADD COLUMN debunked_claims INTEGER DEFAULT 0")
    except: pass
    try: c.execute("ALTER TABLE speakers ADD COLUMN unverified_claims INTEGER DEFAULT 0")
    except: pass
    try: c.execute("ALTER TABLE speakers ADD COLUMN credibility_score REAL DEFAULT 0.0")
    except: pass
    try: c.execute("ALTER TABLE speakers ADD COLUMN analyst_notes TEXT")
    except: pass
    try: c.execute("ALTER TABLE speakers ADD COLUMN rss_feeds TEXT DEFAULT '[]'")
    except: pass

    c.execute("""
        CREATE TABLE IF NOT EXISTS entities (
            name TEXT PRIMARY KEY,
            type TEXT,
            note_count INTEGER DEFAULT 0,
            first_seen TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS claims (
            id TEXT PRIMARY KEY,
            source_id TEXT,
            speaker TEXT,
            claim_text TEXT,
            topic TEXT,
            date TEXT,
            confidence REAL,
            extracted_at TEXT,
            category TEXT, -- prediction, historical, insider, personal
            status TEXT DEFAULT 'unverified', -- verified, debunked, unverified, partial
            verification_source TEXT,
            verified_date TEXT,
            FOREIGN KEY (source_id) REFERENCES sources (id)
        )
    """)
    try: c.execute("ALTER TABLE claims ADD COLUMN category TEXT")
    except: pass
    try: c.execute("ALTER TABLE claims ADD COLUMN status TEXT DEFAULT 'unverified'")
    except: pass
    try: c.execute("ALTER TABLE claims ADD COLUMN verification_source TEXT")
    except: pass
    try: c.execute("ALTER TABLE claims ADD COLUMN verified_date TEXT")
    except: pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS contradictions (
            id TEXT PRIMARY KEY,
            claim_a_id TEXT,
            claim_b_id TEXT,
            type TEXT, -- contradiction, evolution, nuance
            severity INTEGER,
            summary TEXT,
            status TEXT DEFAULT 'open', -- open, noteworthy, resolved
            detected_at TEXT,
            FOREIGN KEY (claim_a_id) REFERENCES claims (id),
            FOREIGN KEY (claim_b_id) REFERENCES claims (id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS timeline_events (
            id TEXT PRIMARY KEY,
            date_str TEXT,
            date_timestamp TEXT,
            description TEXT,
            category TEXT, -- uap_sighting, government_action, disclosure, scientific, personal
            source_notes TEXT, -- JSON array of source filenames
            speakers TEXT, -- JSON array of speaker names
            significance INTEGER, -- 1-10
            detected_at TEXT
        )
    """)
    for speaker in SPEAKERS:
        c.execute("INSERT OR IGNORE INTO speakers (name, active) VALUES (?, 1)", (speaker,))
    conn.commit()
    conn.close()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ── API ROUTES ────────────────────────────────────────────────────────────────

@app.route("/api/status")
def get_status():
    return jsonify({
        "running": pipeline_status["running"],
        "last_run": pipeline_status["last_run"],
        "log": pipeline_status["log"][-50:],
        "worker_alive": source_manager.worker_thread.is_alive(),
        "queue_size": source_manager.queue.qsize(),
        "current_source_id": source_manager.current_source_id
    })

@app.route("/api/speakers", methods=["GET", "POST"])
def get_speakers():
    conn = get_db()
    if request.method == "POST":
        data = request.json
        name = data.get("name")
        if not name:
            return jsonify({"error": "Name is required"}), 400
        try:
            conn.execute("INSERT INTO speakers (name) VALUES (?)", (name,))
            conn.commit()
            log(f"👤 Added new entity: {name}")
            return jsonify({"ok": True})
        except sqlite3.IntegrityError:
            return jsonify({"error": "Entity already exists"}), 400
        finally:
            conn.close()

    speakers = conn.execute("SELECT * FROM speakers ORDER BY name").fetchall()
    result = []
    for s in speakers:
        count = conn.execute("SELECT COUNT(*) as c FROM sources WHERE speaker = ?", (s["name"],)).fetchone()["c"]
        processed = conn.execute("SELECT COUNT(*) as c FROM sources WHERE speaker = ? AND status = 'done'", (s["name"],)).fetchone()["c"]
        result.append({
            "name": s["name"],
            "active": bool(s["active"]),
            "custom_urls": json.loads(s["custom_urls"] or "[]"),
            "rss_feeds": json.loads(s["rss_feeds"] or "[]"),
            "last_checked": s["last_checked"],
            "total_sources": count,
            "processed_sources": processed,
        })
    conn.close()
    return jsonify(result)

@app.route("/api/speakers/<name>/rss", methods=["POST"])
def add_speaker_rss(name):
    data = request.json
    url = data.get("url", "").strip()
    if not url: return jsonify({"error": "URL required"}), 400
    conn = get_db()
    row = conn.execute("SELECT rss_feeds FROM speakers WHERE name = ?", (name,)).fetchone()
    if row:
        feeds = json.loads(row["rss_feeds"] or "[]")
        if url not in feeds:
            feeds.append(url)
            conn.execute("UPDATE speakers SET rss_feeds = ? WHERE name = ?", (json.dumps(feeds), name))
            conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/speakers/<name>/toggle", methods=["POST"])
def toggle_speaker(name):
    conn = get_db()
    current = conn.execute("SELECT active FROM speakers WHERE name = ?", (name,)).fetchone()
    if current:
        new_val = 0 if current["active"] else 1
        conn.execute("UPDATE speakers SET active = ? WHERE name = ?", (new_val, name))
        conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/stats")
def get_stats():
    conn = get_db()
    speakers_active = conn.execute("SELECT COUNT(*) FROM speakers WHERE active = 1").fetchone()[0]
    sources_total = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    awaiting_synthesis = conn.execute("SELECT COUNT(*) FROM sources WHERE status IN ('pending', 'pending_analysis')").fetchone()[0]
    conn.close()
    
    OBSIDIAN_INTERVIEWS.mkdir(parents=True, exist_ok=True)
    notes_count = len(list(OBSIDIAN_INTERVIEWS.glob("*.md")))
    
    return jsonify({
        "speakers": speakers_active,
        "sources": sources_total,
        "pending": awaiting_synthesis,
        "notes": notes_count
    })

@app.route("/api/sources")
def get_sources():
    status_filter = request.args.get("status", None)
    conn = get_db()
    if status_filter == "active":
        sources = conn.execute("SELECT * FROM sources WHERE status IN ('pending', 'queued', 'processing') ORDER BY added_at DESC").fetchall()
    elif status_filter:
        sources = conn.execute("SELECT * FROM sources WHERE status = ? ORDER BY added_at DESC", (status_filter,)).fetchall()
    else:
        sources = conn.execute("SELECT * FROM sources ORDER BY added_at DESC LIMIT 500").fetchall()
    conn.close()
    return jsonify([dict(s) for s in sources])

@app.route("/api/sources/add", methods=["POST"])
def add_manual_source():
    data = request.json
    url = data.get("url", "").strip()
    speaker = data.get("speaker", "Manual").strip()
    source_type = data.get("type", "youtube")

    if not url: return jsonify({"error": "URL required"}), 400

    import hashlib
    source_id = hashlib.md5(url.encode()).hexdigest()[:12]
    if source_type == 'youtube':
        import re
        match = re.search(r"(?:v=|youtu\.be/)([a-zA-Z0-9_-]{11})", url)
        if match: source_id = match.group(1)

    conn = get_db()
    existing = conn.execute("SELECT status FROM sources WHERE id = ?", (source_id,)).fetchone()
    if existing:
        conn.close()
        return jsonify({"error": f"Already in repository (Status: {existing['status']})"}), 400

    conn.execute("""
        INSERT INTO sources (id, title, url, speaker, status, added_at, manual, source_type)
        VALUES (?, ?, ?, ?, 'pending', ?, 1, ?)
    """, (source_id, f"Manual {source_type.upper()}: {url}", url, speaker, datetime.now().isoformat(), source_type))
    conn.commit()
    conn.close()

    source_manager.add(source_id, url, speaker, source_type)
    return jsonify({"ok": True, "id": source_id})

@app.route("/api/sources/upload", methods=["POST"])
def upload_document():
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400
    speaker = request.form.get("speaker", "Manual").strip()

    ext = Path(f.filename).suffix.lower()
    doc_adapter = None
    from adapters import DocumentAdapter
    doc_adapter = DocumentAdapter()
    if ext not in DocumentAdapter.SUPPORTED:
        return jsonify({"error": f"Unsupported format: {ext}"}), 400

    import hashlib, uuid
    safe_name = f"{uuid.uuid4().hex[:8]}_{f.filename}"
    save_path = UPLOAD_DIR / safe_name
    f.save(str(save_path))

    try:
        data = doc_adapter.extract(str(save_path))
    except Exception as e:
        save_path.unlink(missing_ok=True)
        return jsonify({"error": f"Conversion failed: {e}"}), 500

    source_id = hashlib.md5(f"{safe_name}{datetime.now().isoformat()}".encode()).hexdigest()[:12]
    conn = get_db()
    conn.execute("""
        INSERT INTO sources (id, title, url, channel, speaker, status, added_at, manual, source_type)
        VALUES (?, ?, ?, ?, ?, 'pending', ?, 1, 'document')
    """, (source_id, data["title"], f"file://{save_path}", "Document", speaker, datetime.now().isoformat()))
    conn.commit()
    conn.close()

    (UPLOAD_DIR / f"{source_id}_content.md").write_text(data["content"])
    source_manager.add(source_id, f"file://{save_path}", speaker, "document")
    return jsonify({"ok": True, "id": source_id, "title": data["title"]})

@app.route("/api/sources/<source_id>/process", methods=["POST"])
def start_processing(source_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    conn.close()
    if not row: return jsonify({"error": "Source not found"}), 404
    s = dict(row)
    source_manager.add(s["id"], s["url"], s["speaker"], s["source_type"])
    return jsonify({"ok": True})

@app.route("/api/sources/bulk_process", methods=["POST"])
def bulk_process_sources():
    conn = get_db()
    sources = conn.execute("SELECT * FROM sources WHERE status = 'pending'").fetchall()
    count = 0
    for row in sources:
        s = dict(row)
        source_manager.add(s["id"], s["url"], s["speaker"], s["source_type"])
        count += 1
    conn.close()
    return jsonify({"ok": True, "count": count})

@app.route("/api/sources/<source_id>/skip", methods=["POST"])
def skip_source(source_id):
    update_source_status(source_id, "skipped")
    return jsonify({"ok": True})

@app.route("/api/sources/<source_id>/analyze", methods=["POST"])
def analyze_source(source_id):
    prompt_file = AUDIO_DIR / f"{source_id}_prompt.txt"
    if not prompt_file.exists(): return jsonify({"error": "Prompt file not found."}), 404
    subprocess.Popen(["open", str(prompt_file)])
    return jsonify({"ok": True, "prompt_path": str(prompt_file)})

@app.route("/api/sources/analyze_all", methods=["POST"])
def analyze_all_sources():
    conn = get_db()
    sources = conn.execute("SELECT id FROM sources WHERE status = 'pending_analysis'").fetchall()
    count = len(sources)
    conn.close()
    
    if count == 0:
        return jsonify({"ok": True, "count": 0, "message": "No sources pending analysis."})
    
    def run_batch():
        try:
            cmd = [sys.executable, str(BASE_DIR / "Web_App" / "batch_analyzer.py")]
            subprocess.run(cmd, check=True)
        except Exception as e:
            print(f"Batch analysis error: {e}")

    thread = threading.Thread(target=run_batch)
    thread.daemon = True
    thread.start()
    
    return jsonify({"ok": True, "count": count})

@app.route("/api/sources/<source_id>/prompt")
def get_source_prompt(source_id):
    prompt_file = AUDIO_DIR / f"{source_id}_prompt.txt"
    if not prompt_file.exists(): return jsonify({"error": "Not found"}), 404
    return jsonify({"content": prompt_file.read_text()})

@app.route("/api/notes")
def get_notes():
    OBSIDIAN_INTERVIEWS.mkdir(parents=True, exist_ok=True)
    notes = []
    for f in sorted(OBSIDIAN_INTERVIEWS.glob("*.md"), reverse=True)[:200]:
        stat = f.stat()
        entry = {"filename": f.name, "path": str(f), "size": stat.st_size, "created": datetime.fromtimestamp(stat.st_ctime).isoformat(), "speaker": "", "title": f.stem, "tags": [], "topics": []}
        try:
            content = f.read_text(errors="ignore")
            if content.startswith("---"):
                end = content.find("---", 3)
                if end != -1:
                    fm = content[3:end].strip()
                    for line in fm.split("\n"):
                        if line.startswith("speaker:"): entry["speaker"] = line.split(":", 1)[1].strip().strip('"\'')
                        elif line.startswith("title:"): entry["title"] = line.split(":", 1)[1].strip().strip('"\'')
        except: pass
        notes.append(entry)
    return jsonify(notes)

@app.route("/api/notes/<path:filename>")
def get_note_content(filename):
    filepath = OBSIDIAN_INTERVIEWS / filename
    if not filepath.exists(): return jsonify({"error": "Not found"}), 404
    return jsonify({"content": filepath.read_text()})

@app.route("/api/graph")
def get_graph():
    conn = get_db()
    nodes = conn.execute("SELECT * FROM entities").fetchall()
    links = conn.execute("SELECT * FROM entity_cooccurrences").fetchall()
    conn.close()
    return jsonify({"nodes": [dict(n) for n in nodes], "links": [dict(l) for l in links]})

@app.route("/api/radar")
def get_radar():
    conn = get_db()
    contradictions = conn.execute("""
        SELECT c.*, 
               a.claim_text as claim_a_text, a.speaker as speaker_a, a.source_id as source_a,
               b.claim_text as claim_b_text, b.speaker as speaker_b, b.source_id as source_b
        FROM contradictions c
        JOIN claims a ON c.claim_a_id = a.id
        JOIN claims b ON c.claim_b_id = b.id
        ORDER BY c.severity DESC
    """).fetchall()
    conn.close()
    return jsonify([dict(c) for c in contradictions])

@app.route("/api/radar/rebuild", methods=["POST"])
def rebuild_radar():
    from radar import sync_claims_from_notes, RadarEngine
    new_claims = sync_claims_from_notes()
    engine = RadarEngine()
    found = engine.rebuild_all()
    return jsonify({"ok": True, "new_claims": new_claims, "contradictions_found": found})

@app.route("/api/radar/<id>/status", methods=["POST"])
def update_radar_status(id):
    status = request.json.get("status")
    conn = get_db()
    conn.execute("UPDATE contradictions SET status = ? WHERE id = ?", (status, id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/speakers/<name>/stats")
def get_speaker_stats(name):
    conn = get_db()
    speaker = conn.execute("SELECT * FROM speakers WHERE name = ?", (name,)).fetchone()
    claims = conn.execute("SELECT * FROM claims WHERE speaker = ?", (name,)).fetchall()
    conn.close()
    if not speaker: return jsonify({"error": "Speaker not found"}), 404
    return jsonify({
        "speaker": dict(speaker),
        "claims": [dict(c) for c in claims]
    })

@app.route("/api/claims")
def get_claims():
    conn = get_db()
    claims = conn.execute("SELECT * FROM claims ORDER BY speaker, topic").fetchall()
    conn.close()
    return jsonify([dict(c) for c in claims])

@app.route("/api/claims/<id>/verify", methods=["POST"])
def verify_claim(id):
    data = request.json
    status = data.get("status")
    source = data.get("verification_source", "")
    
    conn = get_db()
    conn.execute("""
        UPDATE claims SET status = ?, verification_source = ?, verified_date = ?
        WHERE id = ?
    """, (status, source, datetime.now().isoformat(), id))
    
    # Recalculate speaker stats
    claim = conn.execute("SELECT speaker FROM claims WHERE id = ?", (id,)).fetchone()
    if claim:
        speaker_name = claim["speaker"]
        all_claims = conn.execute("SELECT status FROM claims WHERE speaker = ?", (speaker_name,)).fetchall()
        
        verified = len([c for c in all_claims if c["status"] == 'verified'])
        debunked = len([c for c in all_claims if c["status"] == 'debunked'])
        unverified = len([c for c in all_claims if c["status"] == 'unverified'])
        
        score = 0.0
        if (verified + debunked) > 0:
            score = (verified / (verified + debunked)) * 100
            
        conn.execute("""
            UPDATE speakers SET 
                verified_claims = ?, debunked_claims = ?, unverified_claims = ?, 
                credibility_score = ?
            WHERE name = ?
        """, (verified, debunked, unverified, score, speaker_name))
        
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/speakers/<name>/notes", methods=["POST"])
def update_speaker_notes(name):
    notes = request.json.get("notes")
    conn = get_db()
    conn.execute("UPDATE speakers SET analyst_notes = ? WHERE name = ?", (notes, name))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/timeline")
def get_timeline():
    from timeline_manager import get_timeline_json
    return jsonify(get_timeline_json())

@app.route("/api/timeline/rebuild", methods=["POST"])
def rebuild_timeline():
    from timeline_manager import sync_timeline_from_notes
    count = sync_timeline_from_notes()
    return jsonify({"ok": True, "events_synced": count})

@app.route("/api/graph/rebuild", methods=["POST"])
def rebuild_graph():
    thread = threading.Thread(target=process_graph_bg)
    thread.daemon = True
    thread.start()
    return jsonify({"ok": True})

@app.route("/api/entities/<name>")
def get_entity_details(name):
    conn = get_db()
    entity = conn.execute("SELECT * FROM entities WHERE name = ?", (name,)).fetchone()
    if not entity:
        conn.close()
        return jsonify({"error": "Entity not found"}), 404
    related = conn.execute("""
        SELECT CASE WHEN entity_a = ? THEN entity_b ELSE entity_a END as related_entity, weight, notes
        FROM entity_cooccurrences WHERE entity_a = ? OR entity_b = ? ORDER BY weight DESC
    """, (name, name, name)).fetchall()
    note_files = set()
    for r in related:
        try: note_files.update(json.loads(r["notes"]))
        except: pass
    result = dict(entity)
    result["related"] = [dict(r) for r in related]
    result["notes"] = sorted(list(note_files))
    conn.close()
    return jsonify(result)

@app.route("/api/ask", methods=["POST"])
def ask_vault():
    data = request.json
    question = data.get("question", "").strip()
    if not question: return jsonify({"error": "Question required"}), 400
    try:
        engine = get_engine()
        result = engine.query_vault(question)
        return jsonify(result)
    except Exception as e: return jsonify({"error": str(e)}), 500

@app.route("/api/pipeline/run", methods=["POST"])
def run_pipeline():
    if pipeline_status["running"]: return jsonify({"error": "Pipeline already running"}), 400
    pipeline_status["running"] = True
    pipeline_status["log"] = ["🌍 Initiating pipeline sequence..."]
    thread = threading.Thread(target=run_pipeline_bg)
    thread.daemon = True
    thread.start()
    return jsonify({"ok": True})

@app.route("/api/pipeline/stop", methods=["POST"])
def stop_pipeline():
    pipeline_status["running"] = False
    pipeline_status["log"].append("⛔ Stopped by user")
    return jsonify({"ok": True})

# ── BACKGROUND TASKS ──────────────────────────────────────────────────────────

def log(msg):
    timestamp = datetime.now().strftime("%H:%M:%S")
    line = f"[{timestamp}] {msg}"
    pipeline_status["log"].append(line)
    print(line)

def update_source_status(source_id, status):
    conn = get_db()
    conn.execute("UPDATE sources SET status = ? WHERE id = ?", (status, source_id))
    conn.commit()
    conn.close()

def process_source_task(source_id, url, speaker, source_type):
    import sys
    sys.path.insert(0, str(BASE_DIR))
    try:
        from project_earth import download_audio, transcribe, analyze
        from adapters import ArticleAdapter, RSSAdapter

        video = {"id": source_id, "url": url, "speaker": speaker, "title": url, "channel": "Manual", "upload_date": datetime.now().strftime("%Y%m%d")}
        log(f"📥 Ingesting ({source_type}): {url}")
        update_source_status(source_id, f"ingesting_{source_type}")

        transcript = ""
        if source_type == 'youtube':
            try:
                import yt_dlp
                with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
                    info = ydl.extract_info(url, download=False)
                    video["title"] = info.get("title", url)
                    video["channel"] = info.get("channel", "YouTube")
            except: pass
            audio = download_audio(video)
            if not audio:
                update_source_status(source_id, "error")
                return
            update_source_status(source_id, "transcribing")
            log(f"🎙️ Transcribing: {video['title'][:45]}...")
            def on_progress(p):
                conn = get_db()
                conn.execute("UPDATE sources SET progress = ? WHERE id = ?", (p, source_id))
                conn.commit()
                conn.close()
            transcript = transcribe(audio, progress_callback=on_progress)
            audio.unlink(missing_ok=True)
        elif source_type in ('article', 'website'):
            adapter = ArticleAdapter()
            data = adapter.extract(url)
            video["title"] = data["title"]
            video["channel"] = "Website" if source_type == 'website' else "Web"
            transcript = data["content"]
        elif source_type == 'rss':
            conn = get_db()
            row = conn.execute("SELECT audio_url FROM sources WHERE id = ?", (source_id,)).fetchone()
            conn.close()
            audio_url = row["audio_url"] if row else None
            if not audio_url:
                update_source_status(source_id, "error")
                return
            log(f"📥 Downloading RSS Audio: {video['title'][:45]}...")
            AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            audio_path = AUDIO_DIR / f"{source_id}.mp3"
            import requests
            r = requests.get(audio_url, stream=True)
            with open(audio_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=8192): f.write(chunk)
            update_source_status(source_id, "transcribing")
            log(f"🎙️ Transcribing: {video['title'][:45]}...")
            def on_progress(p):
                conn = get_db()
                conn.execute("UPDATE sources SET progress = ? WHERE id = ?", (p, source_id))
                conn.commit()
                conn.close()
            transcript = transcribe(audio_path, progress_callback=on_progress)
            audio_path.unlink(missing_ok=True)
        elif source_type == 'document':
            content_file = UPLOAD_DIR / f"{source_id}_content.md"
            if content_file.exists():
                transcript = content_file.read_text()
                video["title"] = Path(url.replace("file://", "")).stem if url.startswith("file://") else "Document"
                video["channel"] = "Document"
                content_file.unlink(missing_ok=True)
            else:
                from adapters import DocumentAdapter
                adapter = DocumentAdapter()
                file_path = url.replace("file://", "") if url.startswith("file://") else url
                data = adapter.extract(file_path)
                video["title"] = data["title"]
                video["channel"] = "Document"
                transcript = data["content"]
            log(f"📄 Document loaded: {len(transcript)} chars")
        
        conn = get_db()
        conn.execute("UPDATE sources SET title = ?, channel = ? WHERE id = ?", (video["title"], video["channel"], source_id))
        conn.commit()
        conn.close()

        prompt = analyze(video, transcript)
        AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        (AUDIO_DIR / f"{source_id}_prompt.txt").write_text(prompt)
        update_source_status(source_id, "pending_analysis")
        log(f"✅ Ready: {video['title'][:45]}")
    except Exception as e:
        log(f"❌ Error: {e}")
        update_source_status(source_id, "error")

def run_pipeline_bg():
    pipeline_status["last_run"] = datetime.now().isoformat()
    log("🌍 Project Earth pipeline starting...")
    try:
        from project_earth import search_videos, load_cache, save_cache
        processed = load_cache()
        conn = get_db()
        active_speakers = conn.execute("SELECT name, rss_feeds FROM speakers WHERE active = 1").fetchall()
        conn.close()
        for row in active_speakers:
            if not pipeline_status["running"]: break
            speaker = row["name"]
            rss_feeds = json.loads(row["rss_feeds"] or "[]")
            
            # YouTube Search
            log(f"👤 Searching YouTube: {speaker}")
            videos = search_videos(speaker, 7)
            if videos:
                for video in videos:
                    if not pipeline_status["running"]: break
                    if video["id"] in processed: continue
                    log(f"   🎬 {video['title'][:55]}...")
                    conn = get_db()
                    conn.execute("""
                        INSERT OR IGNORE INTO sources (id, title, url, channel, speaker, upload_date, status, added_at, source_type)
                        VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, 'youtube')
                    """, (video["id"], video["title"], video["url"], video["channel"], video["speaker"], video.get("upload_date", ""), datetime.now().isoformat()))
                    conn.commit()
                    conn.close()
                    processed.add(video["id"])

            # RSS Feeds
            from adapters import RSSAdapter
            adapter = RSSAdapter()
            for feed_url in rss_feeds:
                log(f"📡 Checking RSS: {feed_url[:40]}...")
                try:
                    episodes = adapter.get_latest_episodes(feed_url)
                    for ep in episodes:
                        if ep["id"] in processed: continue
                        log(f"   🎙️ Found Episode: {ep['title'][:45]}...")
                        conn = get_db()
                        conn.execute("""
                            INSERT OR IGNORE INTO sources (id, title, url, channel, speaker, upload_date, status, added_at, source_type, source_feed, audio_url)
                            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, 'rss', ?, ?)
                        """, (ep["id"], ep["title"], ep["url"], ep["channel"], speaker, ep["upload_date"], datetime.now().isoformat(), feed_url, ep["audio_url"]))
                        conn.commit()
                        conn.close()
                        processed.add(ep["id"])
                except Exception as e:
                    log(f"   ⚠️ RSS Error: {e}")
        save_cache(processed)
        log("✅ Pipeline complete.")
    except Exception as e: log(f"❌ Error: {e}")
    finally: pipeline_status["running"] = False

def process_graph_bg():
    log("🕸️ Rebuilding knowledge graph...")
    try:
        import re
        conn = get_db()
        conn.execute("DELETE FROM entities")
        conn.execute("DELETE FROM entity_cooccurrences")
        entities_found = {} # name -> {type, note_count, first_seen}
        cooccurrences = {} # (a, b) -> {weight, notes}
        type_map = {"People": "person", "Programs / Projects": "program", "Organizations": "organization", "Locations": "location", "Technologies / Artifacts": "concept"}
        for f in OBSIDIAN_INTERVIEWS.glob("*.md"):
            content = f.read_text(errors="ignore")
            filename = f.name
            match = re.search(r"## 👥 Entities & Associations\n(.*?)(?:\n##|$)", content, re.DOTALL)
            if not match: continue
            section = match.group(1)
            current_note_entities = []
            for line in section.split("\n"):
                for header, etype in type_map.items():
                    if header in line:
                        links = re.findall(r"\[\[(.*?)\]\]", line)
                        for name in links:
                            if name not in entities_found: entities_found[name] = {"type": etype, "note_count": 0, "first_seen": datetime.fromtimestamp(f.stat().st_ctime).isoformat()}
                            entities_found[name]["note_count"] += 1
                            current_note_entities.append(name)
            current_note_entities = list(set(current_note_entities))
            for i in range(len(current_note_entities)):
                for j in range(i + 1, len(current_note_entities)):
                    a, b = sorted([current_note_entities[i], current_note_entities[j]])
                    if (a, b) not in cooccurrences: cooccurrences[(a, b)] = {"weight": 0, "notes": []}
                    cooccurrences[(a, b)]["weight"] += 1
                    if filename not in cooccurrences[(a, b)]["notes"]: cooccurrences[(a, b)]["notes"].append(filename)
        for name, data in entities_found.items(): conn.execute("INSERT INTO entities (name, type, note_count, first_seen) VALUES (?, ?, ?, ?)", (name, data["type"], data["note_count"], data["first_seen"]))
        for (a, b), data in cooccurrences.items(): conn.execute("INSERT INTO entity_cooccurrences (entity_a, entity_b, weight, notes) VALUES (?, ?, ?, ?)", (a, b, data["weight"], json.dumps(data["notes"])))
        conn.commit()
        conn.close()
        log("✅ Knowledge graph rebuild complete.")
    except Exception as e: log(f"❌ Graph error: {e}")

# ── CONTENT LAB API ──────────────────────────────────────────────────────────

@app.route("/api/content/hooks")
def content_hooks():
    from content_engine.hook_extractor import get_top_hooks
    limit = request.args.get("limit", 100, type=int)
    return jsonify(get_top_hooks(limit))

@app.route("/api/content/extract", methods=["POST"])
def content_extract():
    from content_engine.hook_extractor import extract_all_hooks
    def run_extraction():
        log("🎯 Extracting viral hooks from knowledge base...")
        count = extract_all_hooks()
        log(f"✅ Extracted {count} hook candidates")
    threading.Thread(target=run_extraction, daemon=True).start()
    return jsonify({"ok": True, "message": "Extraction started"})

@app.route("/api/content/script/<hook_id>", methods=["POST"])
def content_script(hook_id):
    from content_engine.script_writer import generate_script_for_hook
    fmt = request.json.get("format") if request.json else None
    result = generate_script_for_hook(hook_id, fmt)
    if result:
        return jsonify({"ok": True, **result})
    return jsonify({"ok": False, "error": "Hook not found or no script generated"})

@app.route("/api/content/voice/<hook_id>", methods=["POST"])
def content_voice(hook_id):
    from content_engine.voice_generator import generate_tts_audio
    data = request.json or {}
    voice = data.get("voice", "en_authoritative")
    engine = data.get("engine", "supertonic")
    def run_voice():
        log(f"🎙️ Generating voice for {hook_id} ({engine})...")
        result = generate_tts_audio(hook_id, voice, engine=engine)
        if result:
            log(f"✅ Voice generated: {result['audio']}")
        else:
            log(f"⚠️ Voice generation failed for {hook_id}")
    threading.Thread(target=run_voice, daemon=True).start()
    return jsonify({"ok": True, "message": f"Voice generation started ({engine})"})

@app.route("/api/content/voice/preview", methods=["POST"])
def voice_preview():
    """Generate a short voice preview sample using Supertonic or edge-tts."""
    data = request.json or {}
    text = data.get("text", "David Grusch testified before Congress about crash retrieval programs.")
    voice = data.get("voice", "en_authoritative")
    engine = data.get("engine", "supertonic")

    import uuid
    preview_id = uuid.uuid4().hex[:8]
    preview_dir = Path("/tmp/project_earth_uploads")
    preview_dir.mkdir(parents=True, exist_ok=True)

    if engine == "supertonic":
        try:
            from content_engine.voice_generator import _generate_supertonic
            output = preview_dir / f"preview_{preview_id}.mp3"
            _generate_supertonic(text, output, voice)
            return send_from_directory(str(preview_dir), f"preview_{preview_id}.mp3", mimetype="audio/mpeg")
        except Exception as e:
            return jsonify({"error": f"Supertonic failed: {e}"}), 500
    else:
        try:
            import asyncio, edge_tts
            from content_engine.voice_generator import EDGE_TTS_VOICES
            edge_voice = EDGE_TTS_VOICES.get(voice, "en-US-GuyNeural")
            output = preview_dir / f"preview_{preview_id}.mp3"
            async def gen():
                comm = edge_tts.Communicate(text, edge_voice)
                with open(str(output), "wb") as f:
                    async for chunk in comm.stream():
                        if chunk["type"] == "audio":
                            f.write(chunk["data"])
            asyncio.run(gen())
            return send_from_directory(str(preview_dir), f"preview_{preview_id}.mp3", mimetype="audio/mpeg")
        except Exception as e:
            return jsonify({"error": f"edge-tts failed: {e}"}), 500

@app.route("/api/content/assemble/<hook_id>", methods=["POST"])
def content_assemble(hook_id):
    from content_engine.video_assembler import assemble_video
    def run_assemble():
        log(f"🎬 Assembling video for {hook_id}...")
        result = assemble_video(hook_id)
        if result and "error" not in result:
            log(f"✅ Video assembled: {result['video']}")
        else:
            log(f"⚠️ Assembly failed: {result}")
    threading.Thread(target=run_assemble, daemon=True).start()
    return jsonify({"ok": True, "message": "Video assembly started"})

@app.route("/api/content/subtitles/<hook_id>", methods=["POST"])
def content_subtitles(hook_id):
    from content_engine.subtitle_burner import process_subtitles
    def run_subs():
        log(f"📝 Burning subtitles for {hook_id}...")
        result = process_subtitles(hook_id)
        if result and "error" not in result:
            log(f"✅ Subtitles burned into video")
        else:
            log(f"⚠️ Subtitle burn failed: {result}")
    threading.Thread(target=run_subs, daemon=True).start()
    return jsonify({"ok": True, "message": "Subtitle burning started"})

@app.route("/api/content/generate/<hook_id>", methods=["POST"])
def content_generate_full(hook_id):
    """Full pipeline: script → voice → assemble → subtitles."""
    from content_engine.script_writer import generate_script_for_hook
    from content_engine.voice_generator import generate_tts_audio
    from content_engine.video_assembler import assemble_video
    from content_engine.subtitle_burner import process_subtitles

    def run_full_pipeline():
        log(f"🚀 Starting full pipeline for {hook_id}...")
        
        # Step 1: Script
        log("📝 Step 1/4: Generating script...")
        script = generate_script_for_hook(hook_id)
        if not script:
            log(f"❌ Script generation failed for {hook_id}")
            return
        
        # Step 2: Voice
        log("🎙️ Step 2/4: Generating voice...")
        voice = generate_tts_audio(hook_id)
        if not voice:
            log(f"❌ Voice generation failed for {hook_id}")
            return
        
        # Step 3: Assemble
        log("🎬 Step 3/4: Assembling video...")
        video = assemble_video(hook_id)
        if not video or "error" in video:
            log(f"❌ Video assembly failed: {video}")
            return
        
        # Step 4: Subtitles
        log("📝 Step 4/4: Burning subtitles...")
        subs = process_subtitles(hook_id)
        
        log(f"✅ Video ready! {video.get('video', '')}")

    threading.Thread(target=run_full_pipeline, daemon=True).start()
    return jsonify({"ok": True, "message": "Full pipeline started"})

@app.route("/api/content/videos")
def content_videos():
    conn = get_db()
    videos = conn.execute(
        "SELECT * FROM video_candidates WHERE status = 'rendered' ORDER BY rendered_at DESC"
    ).fetchall()
    conn.close()
    return jsonify([dict(v) for v in videos])

@app.route("/api/content/videos/<hook_id>/download")
def content_download(hook_id):
    conn = get_db()
    hook = conn.execute("SELECT video_path FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    conn.close()
    if hook and hook["video_path"]:
        p = Path(hook["video_path"])
        if p.exists():
            return send_from_directory(str(p.parent), p.name, as_attachment=True)
    return jsonify({"error": "Video not found"}), 404

@app.route("/api/content/videos/<hook_id>/preview")
def content_preview(hook_id):
    conn = get_db()
    hook = conn.execute("SELECT video_path FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    conn.close()
    if hook and hook["video_path"]:
        p = Path(hook["video_path"])
        if p.exists():
            return send_from_directory(str(p.parent), p.name)
    return jsonify({"error": "Video not found"}), 404


# ── YOUTUBE EPISODES (OpenMontage) ───────────────────────────────────────────

SCRIPTS_DIR = Path(__file__).parent / "content_engine" / "scripts"
EPISODES_OUTPUT_DIR = Path(__file__).parent / "output" / "episodes"

# In-memory job state per package slug
_episode_jobs: dict = {}  # slug → {status, log, output, error}


def _episode_log(slug: str, msg: str) -> None:
    if slug not in _episode_jobs:
        _episode_jobs[slug] = {"status": "running", "log": [], "output": None, "error": None}
    _episode_jobs[slug]["log"].append(msg)
    log(msg)  # also feed the main SSE log


@app.route("/api/content/episodes")
def content_episodes_list():
    """List available production packages and their generation status."""
    packages = []
    if SCRIPTS_DIR.exists():
        for md in sorted(SCRIPTS_DIR.glob("*PRODUCTION*.md")):
            slug = md.stem
            out = EPISODES_OUTPUT_DIR / f"{slug}.mp4"
            job = _episode_jobs.get(slug, {})
            packages.append({
                "slug": slug,
                "filename": md.name,
                "title": _parse_episode_title(md),
                "output_exists": out.exists(),
                "output_path": str(out) if out.exists() else None,
                "output_size_mb": round(out.stat().st_size / (1024 * 1024), 1) if out.exists() else None,
                "status": job.get("status", "idle"),
                "log": job.get("log", [])[-20:],
                "error": job.get("error"),
            })
    return jsonify(packages)


def _parse_episode_title(md_path: Path) -> str:
    try:
        for line in md_path.read_text(encoding="utf-8").splitlines()[:3]:
            m = __import__("re").search(r'"([^"]+)"', line)
            if m:
                return m.group(1)
    except Exception:
        pass
    return md_path.stem


@app.route("/api/content/episodes/generate", methods=["POST"])
def content_episodes_generate():
    """Start OpenMontage episode generation in a background thread."""
    data = request.json or {}
    slug = data.get("slug")
    if not slug:
        return jsonify({"ok": False, "error": "slug required"}), 400

    md_path = SCRIPTS_DIR / f"{slug}.md"
    if not md_path.exists():
        return jsonify({"ok": False, "error": f"Package not found: {slug}.md"}), 404

    if _episode_jobs.get(slug, {}).get("status") == "running":
        return jsonify({"ok": False, "error": "Already running"}), 409

    voice = data.get("voice", "en-US-GuyNeural")
    music = data.get("music", True)
    output_path = EPISODES_OUTPUT_DIR / f"{slug}.mp4"
    EPISODES_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    _episode_jobs[slug] = {"status": "running", "log": [], "output": None, "error": None}

    def run_generation():
        try:
            import sys as _sys
            _sys.path.insert(0, str(Path(__file__).parent))
            from content_engine.openmontage_generator import generate_episode

            # Redirect print to job log
            import io
            class _Capture:
                def write(self, s):
                    s = s.strip()
                    if s:
                        _episode_log(slug, s)
                def flush(self): pass

            cap = _Capture()
            import builtins
            _orig_print = builtins.print
            builtins.print = lambda *a, **k: cap.write(" ".join(str(x) for x in a))

            try:
                result = generate_episode(
                    package_path=str(md_path),
                    output_path=str(output_path),
                    voice=voice,
                    fetch_music=music,
                )
            finally:
                builtins.print = _orig_print

            if result.get("output"):
                _episode_jobs[slug]["status"] = "done"
                _episode_jobs[slug]["output"] = result["output"]
                _episode_log(slug, f"✅ Episode ready: {output_path.name}")
            else:
                err = result.get("error", "Unknown error")
                _episode_jobs[slug]["status"] = "error"
                _episode_jobs[slug]["error"] = err
                _episode_log(slug, f"❌ Generation failed: {err}")
        except Exception as e:
            import traceback
            _episode_jobs[slug]["status"] = "error"
            _episode_jobs[slug]["error"] = str(e)
            _episode_log(slug, f"❌ Exception: {e}")

    threading.Thread(target=run_generation, daemon=True).start()
    return jsonify({"ok": True, "message": "Generation started", "slug": slug})


@app.route("/api/content/episodes/<slug>/status")
def content_episodes_status(slug):
    job = _episode_jobs.get(slug, {"status": "idle", "log": [], "output": None, "error": None})
    out = EPISODES_OUTPUT_DIR / f"{slug}.mp4"
    return jsonify({
        **job,
        "output_exists": out.exists(),
        "output_size_mb": round(out.stat().st_size / (1024 * 1024), 1) if out.exists() else None,
    })


@app.route("/api/content/episodes/<slug>/download")
def content_episodes_download(slug):
    out = EPISODES_OUTPUT_DIR / f"{slug}.mp4"
    if out.exists():
        return send_from_directory(str(out.parent), out.name, as_attachment=True)
    return jsonify({"error": "Video not found"}), 404


@app.route("/")
def index(): return send_from_directory(str(WEB_APP_DIR), "index.html")

@app.route("/<path:path>")
def static_files(path): return send_from_directory(str(WEB_APP_DIR), path)

# ── Community Monitor ─────────────────────────────────────────────────────────

@app.route("/api/community", methods=["GET"])
def community_list():
    source = request.args.get("source")
    topic = request.args.get("topic")
    limit = int(request.args.get("limit", 50))
    from community_monitor import get_posts
    posts = get_posts(source=source, topic=topic, limit=limit)
    return jsonify(posts)

@app.route("/api/community/scan", methods=["POST"])
def community_scan():
    def run_scan():
        log("🌐 Scanning community sources...")
        from community_monitor import scan_all
        total = scan_all()
        log(f"✅ Community scan complete: {total} posts found")
    threading.Thread(target=run_scan, daemon=True).start()
    return jsonify({"ok": True, "message": "Community scan started"})

@app.route("/api/community/topics", methods=["GET"])
def community_topics_list():
    from community_monitor import get_topics
    return jsonify(get_topics())

@app.route("/api/community/topics", methods=["POST"])
def community_topics_add():
    data = request.json or {}
    topic = data.get("topic", "").strip()
    if not topic:
        return jsonify({"error": "Topic required"}), 400
    from community_monitor import add_topic
    add_topic(topic)
    return jsonify({"ok": True})

@app.route("/api/community/topics/<topic>", methods=["DELETE"])
def community_topics_remove(topic):
    from community_monitor import remove_topic
    remove_topic(topic)
    return jsonify({"ok": True})

@app.route("/api/community/stats", methods=["GET"])
def community_stats():
    from community_monitor import get_stats
    return jsonify(get_stats())

if __name__ == "__main__":
    init_db()
    try:
        from community_monitor import init_community_db
        init_community_db()
    except Exception:
        pass
    OBSIDIAN_INTERVIEWS.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    print("\n🌍 Project Earth Dashboard\n   http://localhost:5515\n")
    app.run(host="0.0.0.0", port=5515, debug=False)