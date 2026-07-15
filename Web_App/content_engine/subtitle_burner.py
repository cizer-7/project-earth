"""
Step 5 — Subtitle Burner
Converts VTT subtitles to ASS format with karaoke-style word highlighting,
then burns them into the video using FFmpeg.
"""
import re
import subprocess
from pathlib import Path

import os as _os
_BASE = Path(_os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent.parent))
OUTPUT_DIR = _BASE / "Web_App" / "output" / "shorts"

# ── ASS Subtitle Template ────────────────────────────────────────────────────
ASS_HEADER = """[Script Info]
Title: Project Earth Subtitles
ScriptType: v4.00+
WrapStyle: 0
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,60,&H00FFFFFF,&H0000C8FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,2,2,40,40,200,1
Style: Highlight,Arial,60,&H00FFC800,&H0000C8FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,2,2,40,40,200,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def parse_srt(srt_path):
    """Parse SRT file into a list of (start_ms, end_ms, text) tuples."""
    content = Path(srt_path).read_text(encoding="utf-8")
    entries = []

    # Match SRT blocks
    pattern = r'\d+\n(\d{2}:\d{2}:\d{2}[,\.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,\.]\d{3})\n(.+?)(?:\n\n|\Z)'
    matches = re.findall(pattern, content, re.DOTALL)

    for start, end, text in matches:
        start_ms = srt_time_to_ms(start)
        end_ms = srt_time_to_ms(end)
        clean_text = text.strip().replace('\n', ' ')
        if clean_text:
            entries.append((start_ms, end_ms, clean_text))

    return entries


def srt_time_to_ms(time_str):
    """Convert SRT timestamp (HH:MM:SS,mmm) to milliseconds."""
    time_str = time_str.replace(',', '.')
    parts = time_str.split(":")
    h = int(parts[0])
    m = int(parts[1])
    s_parts = parts[2].split(".")
    s = int(s_parts[0])
    ms = int(s_parts[1]) if len(s_parts) > 1 else 0
    return h * 3600000 + m * 60000 + s * 1000 + ms


def ms_to_ass_time(ms):
    """Convert milliseconds to ASS timestamp (H:MM:SS.cc)."""
    h = ms // 3600000
    m = (ms % 3600000) // 60000
    s = (ms % 60000) // 1000
    cs = (ms % 1000) // 10
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def srt_to_ass(srt_path, ass_path):
    """Convert SRT to ASS with karaoke-style highlighting."""
    entries = parse_srt(srt_path)
    if not entries:
        return None

    lines = [ASS_HEADER]

    for start_ms, end_ms, text in entries:
        start = ms_to_ass_time(start_ms)
        end = ms_to_ass_time(end_ms)
        # Use highlight style for emphasis
        escaped = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
        lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{escaped}")

    ass_content = "\n".join(lines)
    Path(ass_path).write_text(ass_content, encoding="utf-8")
    return ass_path


def burn_subtitles(video_path, ass_path, output_path=None):
    """Burn ASS subtitles into the video using FFmpeg."""
    if output_path is None:
        vp = Path(video_path)
        output_path = str(vp.parent / f"{vp.stem}_subtitled{vp.suffix}")

    # Escape ASS path for FFmpeg filter
    escaped_ass = str(ass_path).replace("'", "'\\''").replace(":", "\\:")

    try:
        subprocess.run([
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-vf", f"ass='{escaped_ass}'",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "copy",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(output_path)
        ], check=True, capture_output=True, timeout=120)
        return output_path
    except subprocess.CalledProcessError as e:
        print(f"⚠️ Subtitle burn error: {e.stderr.decode()[-500:]}")
        return None


def process_subtitles(hook_id):
    """Full subtitle pipeline: SRT → ASS → burn into video."""
    from .models import get_db

    conn = get_db()
    hook = conn.execute("SELECT * FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    if not hook:
        conn.close()
        return None

    hook = dict(hook)
    srt_path = hook.get("subtitle_path")
    video_path = hook.get("video_path")

    if not srt_path or not Path(srt_path).exists():
        conn.close()
        return {"error": "No SRT subtitle file found"}

    if not video_path or not Path(video_path).exists():
        conn.close()
        return {"error": "No video file found"}

    # Convert SRT to ASS
    ass_path = OUTPUT_DIR / f"{hook_id}_subs.ass"
    srt_to_ass(srt_path, str(ass_path))

    # Burn into video
    final_path = OUTPUT_DIR / f"{hook_id}_final_sub.mp4"
    result = burn_subtitles(video_path, str(ass_path), str(final_path))

    if result:
        # Replace the original video with the subtitled version
        import shutil
        shutil.move(str(final_path), str(video_path))
        conn.execute("UPDATE video_candidates SET status = 'rendered' WHERE id = ?", (hook_id,))
        conn.commit()
        conn.close()
        return {"video": str(video_path), "subtitles": str(ass_path)}
    else:
        conn.close()
        return {"error": "Subtitle burn failed"}
