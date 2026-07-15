#!/usr/bin/env python3
"""
Project Earth – Daily Podcast Intelligence Pipeline
Searches YouTube for new videos from target researchers/speakers,
transcribes audio locally with Whisper, and saves structured notes
to Obsidian and Notion.
"""

import os
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

# ── CONFIG ──────────────────────────────────────────────────────────────────

OBSIDIAN_VAULT = Path("/Users/Gerard.Cizer/Documents/Project Earth")
NOTION_PAGE_ID = "de817d74545044dca3af14a6623f8e1a"
DAYS_BACK = 7          # How many days back to look for new videos
WHISPER_MODEL = "small"   # Options: tiny, base, small, medium, large-v2. Use "small" for 3x speed over "medium".
AUDIO_DIR = OBSIDIAN_VAULT / "temp_audio"

SPEAKERS = [
    "Jacques Vallée",
    "Chris Bledsoe",
    "David Grusch",
    "John Kiriakou",
    "Pamela Downes",
    "Gary Nolan",
    "Jesse Michels",
    "Matt LaCroix",
    "Ben van Kerkwyk",
    "AJ Gentile",
    "Jay Anderson",
    "Danny Jones",
    "Alex Ferrari",
    "Gregg Braden",
    "Roger Leir",
    "Robert Bigelow",
    "Diana Pasulka",
    "Tim Alberino",
    "Billy Carson",
    "Chris Ramsay",
    "Jake Barber",
    "Jack Black",
    "Michael Herrera",
    "Matthew Sullivan",
    "Jeremy Corbell",
    "Hal Puthoff",
]

# ── HELPERS ─────────────────────────────────────────────────────────────────

def run(cmd: list[str], capture=True) -> str:
    """Run a shell command and return stdout."""
    result = subprocess.run(cmd, capture_output=capture, text=True)
    if result.returncode != 0 and capture:
        print(f"  ⚠️  Command warning: {result.stderr[:200]}")
    return result.stdout.strip() if capture else ""


def install_deps():
    """Install required Python packages if missing."""
    packages = {
        "yt_dlp": "yt-dlp",
        "faster_whisper": "faster-whisper",
        "notion_client": "notion-client",
    }
    for module, package in packages.items():
        try:
            __import__(module)
        except ImportError:
            print(f"  📦 Installing {package}...")
            subprocess.run([sys.executable, "-m", "pip", "install", package, "-q"])


# ── STEP 1: SEARCH YOUTUBE ───────────────────────────────────────────────────

def search_videos(speaker: str, days_back: int) -> list[dict]:
    """Use yt-dlp to find recent videos mentioning a speaker."""
    import yt_dlp

    after_date = (datetime.now() - timedelta(days=days_back)).strftime("%Y%m%d")
    query = f"{speaker} interview podcast {datetime.now().year}"

    ydl_opts = {
        "quiet": True,
        "extract_flat": True,
        "playlistend": 5,
        "dateafter": after_date,
        "default_search": f"ytsearch10:{query}",
        "ignoreerrors": True,
    }

    videos = []
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            result = ydl.extract_info(f"ytsearch10:{query}", download=False)
            if result and "entries" in result:
                for entry in result["entries"]:
                    if entry and entry.get("duration", 0) > 600:  # min 10 min
                        videos.append({
                            "id": entry.get("id"),
                            "title": entry.get("title", ""),
                            "url": f"https://www.youtube.com/watch?v={entry.get('id')}",
                            "channel": entry.get("channel", entry.get("uploader", "")),
                            "duration": entry.get("duration", 0),
                            "upload_date": entry.get("upload_date", ""),
                            "speaker": speaker,
                        })
        except Exception as e:
            print(f"    ⚠️  Search error for {speaker}: {e}")

    return videos[:3]  # Max 3 videos per speaker per run


# ── STEP 2: DOWNLOAD AUDIO ───────────────────────────────────────────────────

def download_audio(video: dict) -> Path | None:
    """Download audio from a YouTube video."""
    import yt_dlp

    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    output_path = AUDIO_DIR / f"{video['id']}.mp3"

    if output_path.exists():
        print(f"    ✓ Audio already cached")
        return output_path

    ydl_opts = {
        "quiet": True,
        "format": "bestaudio/best",
        "outtmpl": str(AUDIO_DIR / f"{video['id']}.%(ext)s"),
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "128",
        }],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video["url"]])
        return output_path if output_path.exists() else None
    except Exception as e:
        print(f"    ⚠️  Download error: {e}")
        return None


# ── STEP 3: TRANSCRIBE ───────────────────────────────────────────────────────

def transcribe(audio_path: Path, progress_callback=None) -> str:
    """Transcribe audio using mlx-whisper for M4 acceleration."""
    import mlx_whisper

    print(f"    🎙️  Transcribing with MLX (M4 Accelerated)...")
    
    # mlx_whisper.transcribe returns a dict with 'text' and 'segments'
    # It uses the GPU/NPU on Apple Silicon
    repo = f"mlx-community/whisper-{WHISPER_MODEL}-mlx"
    if WHISPER_MODEL.endswith(".en"):
        # For English-only models like 'base.en'
        repo = f"mlx-community/whisper-{WHISPER_MODEL}-mlx"
    
    result = mlx_whisper.transcribe(
        str(audio_path),
        path_or_hf_repo=repo,
    )
    
    transcript = ""
    segments = result.get("segments", [])
    total_segments = len(segments)
    
    for i, segment in enumerate(segments):
        start = segment.get("start", 0)
        text = segment.get("text", "").strip()
        transcript += f"[{int(start//60):02d}:{int(start%60):02d}] {text}\n"
        
        if progress_callback and total_segments > 0:
            progress = int(((i + 1) / total_segments) * 100)
            progress_callback(min(progress, 99))

    if progress_callback:
        progress_callback(100)
        
    print(f"    ✓ Transcribed {len(transcript)} chars using MLX")
    return transcript


# ── STEP 4: ANALYZE WITH CLAUDE ──────────────────────────────────────────────

ANALYSIS_PROMPT = """You are a research analyst for Project Earth — a deep knowledge base about consciousness, UAPs/UFOs, ancient civilizations, hidden history, and the nature of reality.

Analyze this podcast/interview transcript and extract structured knowledge. 
Your goal is to create a highly dense, interconnected network of ideas for an Obsidian knowledge base.

Speaker being interviewed: {speaker}
Video title: {title}
Channel: {channel}
URL: {url}
Date: {date}

TRANSCRIPT:
{transcript}

---

Produce a response in this EXACT Markdown format (no preamble, start directly with the frontmatter):

---
title: "{title}"
date: {date}
speaker: "[[{speaker}]]"
channel: "[[{channel}]]"
source: {url}
tags: [tag1, tag2, tag3, tag4, tag5, tag6, tag7, tag8, tag9, tag10, tag11, tag12, tag13, tag14, tag15]
topics: ["[[topic1]]", "[[topic2]]", "[[topic3]]", "[[topic4]]", "[[topic5]]", "[[topic6]]", "[[topic7]]", "[[topic8]]", "[[topic9]]", "[[topic10]]"]
---

# {speaker} – {title}

## 🎙️ Executive Summary
Write 3-4 dense paragraphs summarizing the core thesis, worldview, and most important claims. Identify the "Narrative Arc" of the conversation.

## 💡 Key Ideas & Concepts
Extract at least 15 distinct concepts. For each one, use [[WikiLinks]] for the title.
### [[Concept Name]]
- **What it is**: 1-2 clear sentences.
- **Why it matters**: How it fits into the broader UAP/Consciousness/History puzzle.
- **Evidence/Context**: Specific details from the transcript.

## 👥 Entities & Associations
Extract and link all significant entities mentioned using [[WikiLinks]].
- **People**: (e.g., [[Jacques Vallée]], [[David Grusch]])
- **Programs / Projects**: (e.g., [[AATIP]], [[Project Blue Book]])
- **Organizations**: (e.g., [[CIA]], [[Pentagon]], [[To The Stars Academy]])
- **Locations**: (e.g., [[Skinwalker Ranch]], [[Giza Plateau]])
- **Technologies / Artifacts**: (e.g., [[Metamaterials]], [[Anti-gravity]], [[Biometrics]])

## 💬 Standout Quotes
(Include 10-15 of the most powerful or specific quotes)
> "[exact quote from transcript]"
> — {speaker}, [context/timestamp]

## 📚 References & Resources Mentioned
List everything mentioned as a potential node:
- **Books**: [[Book Title]]
- **Studies / data**: [[Study Name]]
- **Other links or resources**: 

## 🧩 Connections to Project Earth Themes
Map this interview to the core pillars of Project Earth. Use [[WikiLinks]] for:
[[Consciousness]], [[UAPs]], [[Ancient Civilizations]], [[Suppressed Knowledge]], [[Non-Human Intelligence]], [[Quantum Reality]], [[Deep State]], [[Exopolitics]].

## 📝 Full Transcript
{transcript}

---
## 🎯 RADAR CLAIMS (JSON)
Below is a structured list of atomic claims made in this source.
```json
[
  {{
    "topic": "topic name",
    "claim": "specific claim text",
    "confidence": 0.9,
    "quote": "supporting quote from transcript"
  }},
  ...
]
```

## ⏳ TIMELINE EVENTS (JSON)
Extract all historical or future dates/events mentioned.
```json
[
  {{
    "date": "YYYY-MM-DD or approx",
    "event": "Event description",
    "category": "uap_sighting|government_action|disclosure|scientific|personal",
    "significance": 1-10
  }},
  ...
]
```

---
*Generated by Project Earth pipeline on {today}*
"""

def analyze(video: dict, transcript: str) -> str:
    """
    Format the analysis prompt — Claude Code will process this directly.
    In standalone mode, returns the filled prompt for manual use.
    """
    date_str = video.get("upload_date", datetime.now().strftime("%Y%m%d"))
    try:
        formatted_date = datetime.strptime(date_str, "%Y%m%d").strftime("%Y-%m-%d")
    except:
        formatted_date = datetime.now().strftime("%Y-%m-%d")

    try:
        from compressor import compress_transcript
        transcript, stats = compress_transcript(transcript, min_length=80000)
        if stats["ratio"] > 0:
            print(f"    📦 Compressed: {stats['original']:,} → {stats['compressed']:,} chars ({stats['ratio']}% reduction)")
    except ImportError:
        transcript = transcript[:80000]

    prompt = ANALYSIS_PROMPT.format(
        speaker=video["speaker"],
        title=video["title"],
        channel=video["channel"],
        url=video["url"],
        date=formatted_date,
        transcript=transcript,
        today=datetime.now().strftime("%Y-%m-%d"),
    )
    return prompt


# ── STEP 5: SAVE TO OBSIDIAN ─────────────────────────────────────────────────

def save_to_obsidian(video: dict, content: str) -> Path:
    """Write the Markdown note to the Obsidian vault."""
    folder = OBSIDIAN_VAULT / "Interviews"
    folder.mkdir(parents=True, exist_ok=True)

    date_str = video.get("upload_date", datetime.now().strftime("%Y%m%d"))
    try:
        date_prefix = datetime.strptime(date_str, "%Y%m%d").strftime("%Y-%m-%d")
    except:
        date_prefix = datetime.now().strftime("%Y-%m-%d")

    safe_title = re.sub(r'[\\/*?:"<>|]', "", video["title"])[:60]
    filename = f"{date_prefix} – {video['speaker']} – {safe_title}.md"
    filepath = folder / filename

    filepath.write_text(content, encoding="utf-8")
    print(f"    ✅ Obsidian: {filename}")
    return filepath


# ── STEP 6: SAVE TO NOTION ───────────────────────────────────────────────────

def save_to_notion(video: dict, content: str):
    """Create a page in Notion under the Project Earth database."""
    try:
        from notion_client import Client
    except ImportError:
        print("    ⚠️  notion-client not installed, skipping Notion")
        return

    notion_token = os.environ.get("NOTION_TOKEN")
    if not notion_token:
        print("    ⚠️  NOTION_TOKEN not set, skipping Notion")
        return

    notion = Client(auth=notion_token)

    date_str = video.get("upload_date", datetime.now().strftime("%Y%m%d"))
    try:
        formatted_date = datetime.strptime(date_str, "%Y%m%d").strftime("%Y-%m-%d")
    except:
        formatted_date = datetime.now().strftime("%Y-%m-%d")

    # Split content into chunks (Notion has 2000 char block limit)
    def chunk_text(text: str, size=1900) -> list[str]:
        return [text[i:i+size] for i in range(0, len(text), size)]

    blocks = []
    for chunk in chunk_text(content)[:95]:  # Notion allows max 100 blocks per request
        blocks.append({
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": chunk}}]
            }
        })

    try:
        notion.pages.create(
            parent={"page_id": NOTION_PAGE_ID},
            properties={
                "title": {
                    "title": [{"text": {"content": f"{video['speaker']} – {video['title'][:80]}"}}]
                }
            },
            children=blocks[:50],  # First 50 blocks; Notion API limit
        )
        print(f"    ✅ Notion: page created")
    except Exception as e:
        print(f"    ⚠️  Notion error: {e}")


# ── STEP 7: TRACK PROCESSED VIDEOS ───────────────────────────────────────────

CACHE_FILE = Path.home() / ".project_earth_cache.json"

def load_cache() -> set:
    if CACHE_FILE.exists():
        return set(json.loads(CACHE_FILE.read_text()))
    return set()

def save_cache(processed: set):
    CACHE_FILE.write_text(json.dumps(list(processed)))


# ── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print("\n🌍  PROJECT EARTH — Daily Pipeline")
    print(f"    Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"    Looking back {DAYS_BACK} days\n")

    install_deps()
    processed = load_cache()

    total_new = 0

    for speaker in SPEAKERS:
        print(f"\n👤  {speaker}")
        videos = search_videos(speaker, DAYS_BACK)

        if not videos:
            print(f"    — No new videos found")
            continue

        for video in videos:
            if video["id"] in processed:
                print(f"    — Already processed: {video['title'][:50]}...")
                continue

            print(f"    🎬 {video['title'][:60]}...")
            print(f"       {video['url']}")

            # Download audio
            audio_path = download_audio(video)
            if not audio_path:
                print(f"    ⚠️  Could not download audio, skipping")
                continue

            # Transcribe
            transcript = transcribe(audio_path)
            if not transcript:
                print(f"    ⚠️  Empty transcript, skipping")
                continue

            # Generate analysis prompt (Claude Code will fill this in)
            prompt = analyze(video, transcript)

            # Save prompt to a temp file for Claude Code to process
            prompt_file = AUDIO_DIR / f"{video['id']}_prompt.txt"
            prompt_file.write_text(prompt, encoding="utf-8")

            print(f"\n{'─'*60}")
            print(f"📋  ANALYSIS NEEDED FOR: {video['speaker']} – {video['title'][:50]}")
            print(f"    Prompt saved to: {prompt_file}")
            print(f"    When Claude Code processes this, save the output using:")
            print(f"    save_note(video_data, analyzed_content)")
            print(f"{'─'*60}\n")

            # Mark as processed
            processed.add(video["id"])
            total_new += 1

            # Clean up audio to save space
            audio_path.unlink(missing_ok=True)

    save_cache(processed)
    print(f"\n✅  Done. {total_new} new videos processed this run.\n")


if __name__ == "__main__":
    main()