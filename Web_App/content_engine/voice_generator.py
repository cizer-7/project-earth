"""
Step 3 — Voice Generator
Two modes:
  A) Edge-TTS neural narration (primary, free, no API key)
  B) Original audio clip from YouTube (re-download + timestamp extraction)
"""
import asyncio
import subprocess
import re
from pathlib import Path
from .models import get_db

OUTPUT_DIR = Path("/Users/Gerard.Cizer/Documents/Project Earth/Web_App/output/shorts")
AUDIO_CACHE = Path("/Users/Gerard.Cizer/Documents/Project Earth/temp_audio")

# ── Edge-TTS Voices ──────────────────────────────────────────────────────────
VOICES = {
    "en_authoritative": "en-US-GuyNeural",
    "en_engaging": "en-US-AriaNeural",
    "es_female": "es-MX-DaliaNeural",
    "es_male": "es-ES-AlvaroNeural",
}


async def _generate_tts(text, output_mp3, output_srt, voice="en-US-GuyNeural"):
    """Generate TTS audio + word-level SRT subtitles using edge-tts."""
    import edge_tts

    communicate = edge_tts.Communicate(text, voice)
    submaker = edge_tts.SubMaker()

    with open(output_mp3, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                submaker.feed(chunk)

    # Save SRT subtitles
    with open(output_srt, "w", encoding="utf-8") as f:
        f.write(submaker.get_srt())


def generate_tts_audio(hook_id, voice_key="en_authoritative"):
    """Generate TTS audio for a hook's script."""
    conn = get_db()
    hook = conn.execute("SELECT * FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    if not hook or not hook["script_text"]:
        conn.close()
        return None

    # Clean script text — remove section markers
    script = hook["script_text"]
    clean_text = re.sub(r'\[.*?\]\n', '', script).strip()
    # Remove empty lines
    clean_text = re.sub(r'\n{2,}', '\n', clean_text)

    output_mp3 = OUTPUT_DIR / f"{hook_id}_voice.mp3"
    output_srt = OUTPUT_DIR / f"{hook_id}_subs.srt"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    voice = VOICES.get(voice_key, VOICES["en_authoritative"])

    # Run async TTS
    asyncio.run(_generate_tts(clean_text, str(output_mp3), str(output_srt), voice))

    # Update DB
    conn.execute("""
        UPDATE video_candidates 
        SET audio_path = ?, subtitle_path = ?
        WHERE id = ?
    """, (str(output_mp3), str(output_srt), hook_id))
    conn.commit()
    conn.close()

    return {
        "audio": str(output_mp3),
        "subtitles": str(output_srt),
        "mode": "tts"
    }


def download_youtube_audio(youtube_id):
    """Re-download audio from YouTube for original voice clips."""
    AUDIO_CACHE.mkdir(parents=True, exist_ok=True)
    output_path = AUDIO_CACHE / f"{youtube_id}.m4a"

    if output_path.exists():
        return output_path

    try:
        subprocess.run([
            "yt-dlp",
            "-f", "bestaudio[ext=m4a]",
            "-o", str(output_path),
            f"https://www.youtube.com/watch?v={youtube_id}"
        ], check=True, capture_output=True, timeout=120)
        return output_path
    except Exception as e:
        print(f"⚠️ YouTube download failed: {e}")
        return None


def extract_audio_clip(audio_path, start_sec, duration_sec, output_path):
    """Extract a clip from a longer audio file using ffmpeg."""
    try:
        subprocess.run([
            "ffmpeg", "-y",
            "-i", str(audio_path),
            "-ss", str(start_sec),
            "-t", str(duration_sec),
            "-c:a", "aac", "-b:a", "128k",
            str(output_path)
        ], check=True, capture_output=True, timeout=60)
        return output_path
    except Exception as e:
        print(f"⚠️ Audio extraction failed: {e}")
        return None


def generate_original_audio(hook_id, youtube_id, start_sec, duration_sec=45):
    """Download YouTube audio and extract the relevant clip."""
    full_audio = download_youtube_audio(youtube_id)
    if not full_audio:
        return None

    output_mp3 = OUTPUT_DIR / f"{hook_id}_original.m4a"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    result = extract_audio_clip(full_audio, start_sec, duration_sec, output_mp3)
    if not result:
        return None

    conn = get_db()
    conn.execute("UPDATE video_candidates SET audio_path = ? WHERE id = ?",
                 (str(output_mp3), hook_id))
    conn.commit()
    conn.close()

    return {
        "audio": str(output_mp3),
        "mode": "original"
    }
