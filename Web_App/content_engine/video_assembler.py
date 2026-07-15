"""
Step 4 — Video Assembler
Composes final 1080x1920 vertical video using MoviePy + Pillow.
Layers: background → speaker card → text overlay → CTA bar.
"""
import os
import json
import requests
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from .models import get_db

import os as _os
_BASE = Path(_os.environ.get("PROJECT_EARTH_DIR", Path(__file__).parent.parent.parent))
OUTPUT_DIR = _BASE / "Web_App" / "output" / "shorts"
ASSETS_DIR = _BASE / "Web_App" / "assets"
STOCK_DIR = ASSETS_DIR / "stock"

PEXELS_API_KEY = "nZzmQdyIm1SSLU1JQTy4xlRp23VgxuTtgNiTRuSmloyQBCdf1cRM6JI9"

# ── Video Dimensions ─────────────────────────────────────────────────────────
WIDTH = 1080
HEIGHT = 1920

# ── Colors (Project Earth palette) ───────────────────────────────────────────
BG_COLOR = (10, 14, 18)          # #0a0e12
BG_COLOR_2 = (26, 30, 34)       # #1a1e22
ACCENT_CYAN = (0, 200, 255)     # #00c8ff
ACCENT_GREEN = (0, 255, 157)    # #00ff9d
TEXT_WHITE = (255, 255, 255)
TEXT_DIM = (120, 130, 140)
DANGER_RED = (255, 77, 77)


def get_font(size=40, bold=False):
    """Get a system font for text rendering."""
    # Try common system fonts
    font_paths = [
        "/System/Library/Fonts/SFPro-Bold.otf" if bold else "/System/Library/Fonts/SFPro-Regular.otf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
    ]
    for fp in font_paths:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def wrap_text(text, font, max_width, draw):
    """Wrap text to fit within max_width."""
    words = text.split()
    lines = []
    current_line = ""
    for word in words:
        test_line = f"{current_line} {word}".strip()
        bbox = draw.textbbox((0, 0), test_line, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current_line = test_line
        else:
            if current_line:
                lines.append(current_line)
            current_line = word
    if current_line:
        lines.append(current_line)
    return lines


def fetch_stock_video(query, orientation="portrait"):
    """Fetch a stock video from Pexels API."""
    STOCK_DIR.mkdir(parents=True, exist_ok=True)
    
    try:
        headers = {"Authorization": PEXELS_API_KEY}
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            params={"query": query, "orientation": orientation, "per_page": 3, "size": "medium"},
            headers=headers,
            timeout=15
        )
        data = resp.json()
        
        if not data.get("videos"):
            return None
        
        # Get the first video's HD file
        video = data["videos"][0]
        video_files = video.get("video_files", [])
        
        # Prefer 1080 height or closest
        best = None
        for vf in video_files:
            if vf.get("height", 0) >= 1080 and vf.get("width", 0) >= 720:
                best = vf
                break
        if not best and video_files:
            best = video_files[0]
        
        if not best:
            return None
        
        # Download
        video_url = best["link"]
        safe_query = query.replace(" ", "_")[:20]
        cache_path = STOCK_DIR / f"stock_{safe_query}_{video['id']}.mp4"
        
        if cache_path.exists():
            return str(cache_path)
        
        r = requests.get(video_url, timeout=60)
        cache_path.write_bytes(r.content)
        return str(cache_path)
    except Exception as e:
        print(f"⚠️ Pexels API error: {e}")
        return None


def get_stock_query(hook_text, speaker=""):
    """Determine the best stock footage search query based on content."""
    text_lower = hook_text.lower()
    if any(kw in text_lower for kw in ["uap", "ufo", "spacecraft", "craft", "crash"]):
        return "night sky stars"
    if any(kw in text_lower for kw in ["government", "pentagon", "classified", "congress"]):
        return "government building"
    if any(kw in text_lower for kw in ["ancient", "pyramid", "civilization", "megalith"]):
        return "ancient ruins"
    if any(kw in text_lower for kw in ["consciousness", "meditation", "psychic", "mind"]):
        return "meditation cosmic"
    if any(kw in text_lower for kw in ["ocean", "underwater", "deep sea"]):
        return "deep ocean"
    return "space galaxy"


def generate_background_frame():
    """Generate a dark gradient background frame."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    
    # Gradient from top to bottom
    for y in range(HEIGHT):
        ratio = y / HEIGHT
        r = int(BG_COLOR[0] * (1 - ratio) + BG_COLOR_2[0] * ratio)
        g = int(BG_COLOR[1] * (1 - ratio) + BG_COLOR_2[1] * ratio)
        b = int(BG_COLOR[2] * (1 - ratio) + BG_COLOR_2[2] * ratio)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b))
    
    # Add subtle grid lines
    for x in range(0, WIDTH, 60):
        draw.line([(x, 0), (x, HEIGHT)], fill=(20, 25, 30), width=1)
    for y in range(0, HEIGHT, 60):
        draw.line([(0, y), (WIDTH, y)], fill=(20, 25, 30), width=1)
    
    return img


def generate_speaker_card(speaker, hook_type="quote"):
    """Generate a speaker name card overlay."""
    img = Image.new("RGBA", (WIDTH, 200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    # Semi-transparent background bar
    draw.rectangle([(40, 20), (WIDTH - 40, 180)], fill=(0, 0, 0, 180))
    draw.rectangle([(40, 20), (44, 180)], fill=ACCENT_CYAN + (255,))  # Left accent bar
    
    # Speaker name
    font_name = get_font(42, bold=True)
    draw.text((70, 45), speaker.upper(), fill=ACCENT_CYAN + (255,), font=font_name)
    
    # Hook type badge
    font_badge = get_font(20)
    badge_text = hook_type.upper()
    draw.text((70, 110), f"⬤ {badge_text}", fill=ACCENT_GREEN + (255,), font=font_badge)
    
    # "PROJECT EARTH" watermark
    font_small = get_font(18)
    draw.text((WIDTH - 300, 130), "PROJECT EARTH", fill=TEXT_DIM + (200,), font=font_small)
    
    return img


def generate_quote_frame(text, speaker):
    """Generate a full frame with the quote text centered."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    # Quote text area
    font_quote = get_font(48, bold=True)
    margin = 80
    max_text_width = WIDTH - margin * 2
    
    lines = wrap_text(text, font_quote, max_text_width, draw)
    
    line_height = 65
    total_text_height = len(lines) * line_height
    start_y = (HEIGHT - total_text_height) // 2 - 50
    
    # Opening quote mark
    font_mark = get_font(120)
    draw.text((margin - 10, start_y - 100), '"', fill=ACCENT_CYAN + (60,), font=font_mark)
    
    # Render lines
    for i, line in enumerate(lines):
        y = start_y + i * line_height
        draw.text((margin, y), line, fill=TEXT_WHITE + (255,), font=font_quote)
    
    # Speaker attribution below
    font_attr = get_font(28)
    attr_y = start_y + total_text_height + 40
    draw.text((margin, attr_y), f"— {speaker}", fill=ACCENT_CYAN + (200,), font=font_attr)
    
    return img


def generate_cta_bar():
    """Generate a call-to-action bar for the bottom of the video."""
    img = Image.new("RGBA", (WIDTH, 160), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    
    # Background
    draw.rectangle([(0, 0), (WIDTH, 160)], fill=(0, 0, 0, 200))
    draw.rectangle([(0, 0), (WIDTH, 3)], fill=ACCENT_GREEN + (255,))
    
    # CTA text
    font = get_font(32, bold=True)
    draw.text((WIDTH // 2 - 200, 50), "FOLLOW FOR MORE", fill=ACCENT_GREEN + (255,), font=font)
    
    font_small = get_font(22)
    draw.text((WIDTH // 2 - 150, 100), "Project Earth Intelligence", fill=TEXT_DIM + (200,), font=font_small)
    
    return img


def assemble_video(hook_id):
    """Assemble the full video for a hook candidate."""
    conn = get_db()
    hook = conn.execute("SELECT * FROM video_candidates WHERE id = ?", (hook_id,)).fetchone()
    if not hook:
        conn.close()
        return None

    hook = dict(hook)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    audio_path = hook.get("audio_path")
    if not audio_path or not Path(audio_path).exists():
        conn.close()
        return {"error": "No audio generated yet. Run voice generation first."}

    # 1. Get audio duration
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", audio_path],
            capture_output=True, text=True, timeout=10
        )
        duration = float(result.stdout.strip())
    except Exception:
        duration = 45.0

    # 2. Generate static frames
    bg_frame = generate_background_frame()
    bg_path = OUTPUT_DIR / f"{hook_id}_bg.png"
    bg_frame.save(str(bg_path))

    speaker_card = generate_speaker_card(hook["speaker"], hook.get("hook_type", "quote"))
    speaker_path = OUTPUT_DIR / f"{hook_id}_speaker.png"
    speaker_card.save(str(speaker_path))

    quote_frame = generate_quote_frame(hook["hook_text"], hook["speaker"])
    quote_path = OUTPUT_DIR / f"{hook_id}_quote.png"
    quote_frame.save(str(quote_path))

    cta_bar = generate_cta_bar()
    cta_path = OUTPUT_DIR / f"{hook_id}_cta.png"
    cta_bar.save(str(cta_path))

    # 3. Try to get stock video background
    stock_query = get_stock_query(hook["hook_text"], hook["speaker"])
    stock_video = fetch_stock_video(stock_query)

    # 4. Compose with FFmpeg
    output_video = OUTPUT_DIR / f"{hook_id}_final.mp4"
    thumbnail_path = OUTPUT_DIR / f"{hook_id}_thumb.png"

    if stock_video:
        # Use stock video as background
        ffmpeg_cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", stock_video,           # Background video (loop)
            "-i", audio_path,                                     # Audio
            "-i", str(speaker_path),                              # Speaker card overlay
            "-i", str(quote_path),                                # Quote overlay
            "-i", str(cta_path),                                  # CTA overlay
            "-filter_complex",
            f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},setsar=1,format=rgba,"
            f"colorchannelmixer=aa=0.4[bg];"                      # Darken background
            f"[bg][2:v]overlay=0:80[v1];"                         # Speaker card at top
            f"[v1][3:v]overlay=0:0[v2];"                          # Quote centered
            f"[v2][4:v]overlay=0:{HEIGHT-160}[vout]",             # CTA at bottom
            "-map", "[vout]",
            "-map", "1:a",
            "-t", str(min(duration, 60)),
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(output_video)
        ]
    else:
        # Use static background
        ffmpeg_cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", str(bg_path),                    # Static background
            "-i", audio_path,                                     # Audio
            "-i", str(speaker_path),                              # Speaker card
            "-i", str(quote_path),                                # Quote
            "-i", str(cta_path),                                  # CTA
            "-filter_complex",
            f"[0:v]scale={WIDTH}:{HEIGHT},format=rgba[bg];"
            f"[bg][2:v]overlay=0:80[v1];"
            f"[v1][3:v]overlay=0:0[v2];"
            f"[v2][4:v]overlay=0:{HEIGHT-160}[vout]",
            "-map", "[vout]",
            "-map", "1:a",
            "-t", str(min(duration, 60)),
            "-shortest",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(output_video)
        ]

    try:
        subprocess.run(ffmpeg_cmd, check=True, capture_output=True, timeout=120)
    except subprocess.CalledProcessError as e:
        print(f"⚠️ FFmpeg error: {e.stderr.decode()[-500:]}")
        return {"error": f"FFmpeg failed: {e.stderr.decode()[-200:]}"}

    # 5. Generate thumbnail (first frame)
    try:
        subprocess.run([
            "ffmpeg", "-y", "-i", str(output_video),
            "-vframes", "1", "-q:v", "2", str(thumbnail_path)
        ], capture_output=True, timeout=15)
    except Exception:
        pass

    # 6. Update DB
    conn.execute("""
        UPDATE video_candidates 
        SET video_path = ?, thumbnail_path = ?, status = 'rendered',
            rendered_at = datetime('now')
        WHERE id = ?
    """, (str(output_video), str(thumbnail_path), hook_id))
    conn.commit()
    conn.close()

    # 7. Clean up intermediate files
    for f in [bg_path, speaker_path, quote_path, cta_path]:
        f.unlink(missing_ok=True)

    return {
        "video": str(output_video),
        "thumbnail": str(thumbnail_path),
        "duration": duration
    }
