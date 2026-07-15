"""
Step 3 — Voice Generator
Three modes:
  A) Supertonic neural narration (local, high quality, no API key)
  B) Edge-TTS neural narration (fallback, free, requires internet)
  C) Original audio clip from YouTube (re-download + timestamp extraction)
"""
import asyncio
import subprocess
import re
import wave
import struct
from pathlib import Path
from .models import get_db

import os as _os
_BASE = Path(_os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent.parent))
OUTPUT_DIR = _BASE / "Web_App" / "output" / "shorts"
AUDIO_CACHE = _BASE / "temp_audio"

# ── Voice Mappings ────────────────────────────────────────────────────────────
# Supertonic voices (local, high quality)
SUPERTONIC_VOICES = {
    "en_authoritative": "M3",   # Polished, authoritative
    "en_engaging": "F4",        # Bright, cheerful
    "es_female": "F1",          # Calm
    "es_male": "M2",            # Deep, robust
}

# Edge-TTS voices (cloud fallback)
EDGE_TTS_VOICES = {
    "en_authoritative": "en-US-GuyNeural",
    "en_engaging": "en-US-AriaNeural",
    "es_female": "es-MX-DaliaNeural",
    "es_male": "es-ES-AlvaroNeural",
}

VOICES = EDGE_TTS_VOICES  # Default for backward compatibility


def _wav_to_mp3(wav_path, mp3_path):
    """Convert WAV to MP3 via ffmpeg."""
    subprocess.run([
        "ffmpeg", "-y", "-i", str(wav_path),
        "-codec:a", "libmp3lame", "-b:a", "128k",
        str(mp3_path)
    ], capture_output=True, timeout=30)
    wav_path.unlink(missing_ok=True)
    return mp3_path


def _generate_supertonic(text, output_mp3, voice_key="en_authoritative"):
    """Generate TTS audio using Supertonic (local, offline)."""
    from supertonic import TTS
    tts = TTS(auto_download=True)
    voice_name = SUPERTONIC_VOICES.get(voice_key, "M3")
    style = tts.get_voice_style(voice_name=voice_name)
    wav, duration = tts.synthesize(text=text, lang="en", voice_style=style)
    # Save as WAV first, then convert to MP3
    wav_path = output_mp3.with_suffix(".wav")
    tts.save_audio(wav, str(wav_path))
    return _wav_to_mp3(wav_path, output_mp3)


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


def generate_tts_audio(hook_id, voice_key="en_authoritative", engine="supertonic"):
    """Generate TTS audio for a hook's script.
    
    Args:
        engine: 'supertonic' (local, high quality) or 'edge-tts' (cloud, has SRT support)
    """
    conn = get_db()
    hook = conn.execute("SELECT * FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    if not hook or not hook["script_text"]:
        conn.close()
        return None

    # Clean script text — remove section markers
    script = hook["script_text"]
    clean_text = re.sub(r'\[.*?\]\n', '', script).strip()
    clean_text = re.sub(r'\n{2,}', '\n', clean_text)

    output_mp3 = OUTPUT_DIR / f"{hook_id}_voice.mp3"
    output_srt = OUTPUT_DIR / f"{hook_id}_subs.srt"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if engine == "supertonic":
        try:
            _generate_supertonic(clean_text, output_mp3, voice_key)
            # Generate SRT via edge-tts as fallback (Supertonic lacks word timestamps)
            edge_voice = EDGE_TTS_VOICES.get(voice_key, EDGE_TTS_VOICES["en_authoritative"])
            asyncio.run(_generate_tts(clean_text, output_srt.with_suffix(".mp3"), output_srt, edge_voice))
            output_srt.with_suffix(".mp3").unlink(missing_ok=True)
        except Exception as e:
            print(f"⚠️ Supertonic failed, falling back to edge-tts: {e}")
            engine = "edge-tts"

    if engine == "edge-tts":
        edge_voice = EDGE_TTS_VOICES.get(voice_key, EDGE_TTS_VOICES["en_authoritative"])
        asyncio.run(_generate_tts(clean_text, str(output_mp3), str(output_srt), edge_voice))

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
        "mode": f"tts_{engine}"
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
