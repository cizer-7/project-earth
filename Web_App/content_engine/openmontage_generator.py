"""
OpenMontage integration for Project Earth.

Converts a production-package Markdown file (shot list + narration blocks)
into a finished 1920×1080 MP4 using OpenMontage's tool suite:
  - Pexels stock footage for every shot slot
  - edge-tts for free narration (or ElevenLabs if ELEVENLABS_API_KEY is set)
  - audio_mixer for VO + music bed
  - video_stitch + video_trimmer for final assembly

Usage (CLI):
  python -m content_engine.scripts.generate_video \
      --package scripts/EGYPT_01_PRODUCTION_seedance_8min.md \
      --output output/egypt_ep1.mp4

Usage (Python):
  from content_engine.openmontage_generator import generate_episode
  generate_episode(
      package_path="scripts/EGYPT_01_PRODUCTION_seedance_8min.md",
      output_path="output/egypt_ep1.mp4",
  )
"""

from __future__ import annotations

import os
import re
import sys
import json
import asyncio
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# ── OpenMontage path ──────────────────────────────────────────────────────────
_OPENMONTAGE_ROOT = Path(__file__).resolve().parents[2] / "OpenMontage"
if str(_OPENMONTAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_OPENMONTAGE_ROOT))

# Load OpenMontage .env so tools can find API keys
def _load_openmontage_env() -> None:
    env_path = _OPENMONTAGE_ROOT / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val

_load_openmontage_env()

# ── Output dirs ───────────────────────────────────────────────────────────────
_DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output" / "episodes"
_DEFAULT_ASSETS_DIR = Path(__file__).resolve().parents[1] / "output" / "episode_assets"

# ── Pexels search query map ────────────────────────────────────────────────────
# Maps Seedance-style keywords to Pexels-friendly search terms.
_KEYWORD_MAP: list[tuple[str, str]] = [
    ("pyramid", "egypt pyramids giza"),
    ("sphinx", "sphinx egypt giza"),
    ("satellite", "satellite orbit earth space"),
    ("radar", "earth radar aerial technology"),
    ("vibration|vibrat", "sand desert wind particles"),
    ("swimming pool", "swimming pool water ripples"),
    ("underground|cavern|cave", "underground cave tunnel"),
    ("cathedral|chamber", "ancient cave chamber"),
    ("spiral|coil|cylinder", "spiral architecture abstract"),
    ("scan|tomograph|monitor|screen", "computer screen data visualization"),
    ("mountain|italian mountain|gran sasso", "mountain landscape italy"),
    ("ancient egyptian worker|hieroglyph|mural", "ancient egypt temple hieroglyphs"),
    ("flood|comet|impact|glacier", "flood disaster wave"),
    ("ice age|ice sheet|glacier", "glacier arctic ice"),
    ("desert|sahara|sand", "desert sand dunes egypt"),
    ("sunrise|sunset|golden hour|dusk|dawn", "egypt sunrise desert"),
    ("camel|caravan", "camel desert travel"),
    ("tourist|tourist", "giza pyramid tourists"),
    ("granite|diorite|vase|stone vessel", "ancient stone artifacts museum"),
    ("museum|display case", "museum ancient artifacts display"),
    ("3d scanner|industrial scanner|cnc|lathe", "industrial machine technology"),
    ("stonehenge", "stonehenge stones uk"),
    ("peru|inca|polygonal wall", "peru machu picchu ancient"),
    ("turkey|gobekli", "turkey ancient ruins"),
    ("river|aquifer|water flowing|underground river", "underground river cave water"),
    ("energy|shimmer|heat haze", "energy waves light abstract"),
    ("space|earth from space", "earth from space satellite"),
    ("aurora|aurora borealis", "northern lights aurora"),
    ("news|headline|fake news", "newspaper headlines media"),
    ("archive|filing cabinet", "archive library books"),
    ("robot|drone|robotic", "robot technology futuristic"),
    ("conference|bologna|scientists", "science conference presentation"),
    ("soul|figure|mystical|initiation", "meditation light spiritual"),
    ("cia|declassified|stargate|psychic", "government documents classified"),
    ("sarcophagus|coffin|king's chamber|granite box", "ancient egypt tomb sarcophagus"),
    ("grand gallery", "egypt pyramid interior stone"),
    ("hydrogen|chemistry|industrial|reaction", "chemistry laboratory industrial"),
    ("control room|operator|monitors", "control room screens technology"),
    ("shovel|excavation|permit|closed gate", "construction barrier restricted"),
]

_FALLBACK_QUERY = "egypt ancient history documentary"


@dataclass
class Shot:
    number: int
    duration_sec: int
    prompt: str
    section: str
    pexels_query: str = ""

    def __post_init__(self) -> None:
        if not self.pexels_query:
            self.pexels_query = _prompt_to_query(self.prompt)


@dataclass
class NarrationBlock:
    label: str          # e.g. "S1", "S2"
    timecode: str       # e.g. "0:00–0:20"
    text: str


@dataclass
class ProductionPackage:
    title: str
    style_anchor: str
    shots: list[Shot]
    narration: list[NarrationBlock]
    assembly_map: list[dict]    # [{section, shots, vo_block, time}]


def _prompt_to_query(prompt: str) -> str:
    """Convert a Seedance-style prompt into a Pexels search query."""
    p = prompt.lower()
    for pattern, query in _KEYWORD_MAP:
        if re.search(pattern, p):
            return query
    # Fallback: take the first 3–5 meaningful words of the prompt
    words = re.findall(r'\b[a-z]{4,}\b', p)
    return " ".join(words[:4]) if words else _FALLBACK_QUERY


# ── Markdown parser ───────────────────────────────────────────────────────────

def parse_production_package(md_path: str | Path) -> ProductionPackage:
    """Parse a production-package .md file into a structured object."""
    text = Path(md_path).read_text(encoding="utf-8")

    # Title
    title_m = re.search(r'^#\s+🎬\s+PRODUCTION PACKAGE\s*[—–-]+\s*"([^"]+)"', text, re.M)
    title = title_m.group(1) if title_m else Path(md_path).stem

    # Style anchor
    anchor_m = re.search(r'`(cinematic documentary[^`]+)`', text)
    style_anchor = anchor_m.group(1) if anchor_m else ""

    # Narration blocks  [S1 · HOOK — 0:00–0:20]
    narration: list[NarrationBlock] = []
    for m in re.finditer(
        r'### \[(S\d+)\s*[·•]\s*[^—\n]+(?:[—–]\s*([\d:]+–[\d:]+))?\]\n(.*?)(?=\n### |\n---|\Z)',
        text, re.DOTALL
    ):
        label = m.group(1)
        timecode = m.group(2) or ""
        raw = m.group(3)
        # Extract quoted VO lines
        vo_lines = re.findall(r'>\s*(.+)', raw)
        block_text = " ".join(line.strip() for line in vo_lines)
        if block_text:
            narration.append(NarrationBlock(label=label, timecode=timecode, text=block_text))

    # Shot list — table rows
    shots: list[Shot] = []
    current_section = ""
    for line in text.splitlines():
        # Section header e.g. "### S1 · HOOK (shots 1–2)"
        sec_m = re.match(r'^###\s+(S\d+\s*[·•]\s*[A-Z ]+)', line)
        if sec_m:
            current_section = sec_m.group(1).strip()
            continue
        # Table row: | 1 | 10s | Aerial drone shot... |
        row_m = re.match(r'^\|\s*(\d+)\s*\|\s*(\d+)s\s*\|(.+)\|', line)
        if row_m:
            num = int(row_m.group(1))
            dur = int(row_m.group(2))
            prompt = row_m.group(3).strip()
            shots.append(Shot(number=num, duration_sec=dur, prompt=prompt, section=current_section))

    # Assembly map
    assembly_map: list[dict] = []
    in_table = False
    for line in text.splitlines():
        if "| Section |" in line:
            in_table = True
            continue
        if in_table:
            if not line.startswith("|"):
                break
            parts = [p.strip() for p in line.strip("|").split("|")]
            if len(parts) >= 4 and parts[0] not in ("---", "Section"):
                assembly_map.append({
                    "section": parts[0],
                    "shots": parts[1],
                    "vo_block": parts[2],
                    "time": parts[3],
                })

    return ProductionPackage(
        title=title,
        style_anchor=style_anchor,
        shots=shots,
        narration=narration,
        assembly_map=assembly_map,
    )


# ── Stock footage fetcher ─────────────────────────────────────────────────────

def _fetch_clip(shot: Shot, assets_dir: Path) -> Optional[str]:
    """Download one stock clip for a shot. Returns local file path or None."""
    try:
        from tools.video.pexels_video import PexelsVideo
    except ImportError:
        return None

    slot_dir = assets_dir / f"shot_{shot.number:02d}"
    slot_dir.mkdir(parents=True, exist_ok=True)
    output_file = str(slot_dir / f"raw.mp4")

    tool = PexelsVideo()
    result = tool.execute({
        "query": shot.pexels_query,
        "orientation": "landscape",
        "size": "medium",
        "min_duration": shot.duration_sec,
        "preferred_quality": "hd",
        "output_path": output_file,
    })

    if result.success and result.data:
        path = result.data.get("output") or (result.artifacts[0] if result.artifacts else None)
        if path and Path(path).exists():
            return path

    # Try a broader fallback query
    fallback = " ".join(shot.pexels_query.split()[:2]) if shot.pexels_query else "egypt"
    fallback_file = str(slot_dir / f"raw_fallback.mp4")
    result2 = tool.execute({
        "query": fallback,
        "orientation": "landscape",
        "size": "medium",
        "min_duration": max(5, shot.duration_sec - 5),
        "preferred_quality": "hd",
        "output_path": fallback_file,
    })
    if result2.success and result2.data:
        path = result2.data.get("output") or (result2.artifacts[0] if result2.artifacts else None)
        if path and Path(path).exists():
            return path

    return None


# ── Trim clip to exact duration ───────────────────────────────────────────────

def _trim_clip(input_path: str, duration_sec: int, output_path: str) -> bool:
    """Trim a clip to exactly `duration_sec` seconds using FFmpeg."""
    cmd = [
        "ffmpeg", "-y",
        "-i", input_path,
        "-t", str(duration_sec),
        "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-an",
        "-pix_fmt", "yuv420p",
        output_path,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        return True
    except subprocess.CalledProcessError as e:
        print(f"  ⚠️  trim failed for {input_path}: {e.stderr.decode()[-200:]}")
        return False


# ── VO narration (Supertonic local / edge-tts fallback) ──────────────────────

SUPERTONIC_VOICE_MAP = {"en-US-GuyNeural": "M2", "en-US-AriaNeural": "F4", "en-US-DavisNeural": "M3"}


def _generate_vo_block_supertonic(text: str, output_mp3: Path, voice: str) -> bool:
    """Generate a VO block using Supertonic (local, offline, high quality)."""
    try:
        from supertonic import TTS as SupertonicTTS
        tts = SupertonicTTS(auto_download=True)
        voice_name = SUPERTONIC_VOICE_MAP.get(voice, "M2")
        style = tts.get_voice_style(voice_name=voice_name)
        wav, duration = tts.synthesize(text=text, lang="en", voice_style=style)
        wav_path = output_mp3.with_suffix(".wav")
        tts.save_audio(wav, str(wav_path))
        subprocess.run([
            "ffmpeg", "-y", "-i", str(wav_path),
            "-codec:a", "libmp3lame", "-b:a", "128k",
            str(output_mp3)
        ], capture_output=True, timeout=30)
        wav_path.unlink(missing_ok=True)
        return output_mp3.exists() and output_mp3.stat().st_size > 0
    except Exception as e:
        print(f"  ⚠️  Supertonic error: {e}")
        return False


async def _generate_vo_block_edge(text: str, output_mp3: Path, voice: str) -> bool:
    """Generate a VO block using edge-tts (cloud, free)."""
    try:
        import edge_tts
    except ImportError:
        print("  ⚠️  edge-tts not installed. Run: pip install edge-tts")
        return False

    try:
        communicate = edge_tts.Communicate(text, voice)
        with open(str(output_mp3), "wb") as f:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
        return output_mp3.exists() and output_mp3.stat().st_size > 0
    except Exception as e:
        print(f"  ⚠️  edge-tts error: {e}")
        return False


def generate_narration(package: ProductionPackage, audio_dir: Path, voice: str = "en-US-GuyNeural", engine: str = "supertonic") -> list[str]:
    """Generate all narration blocks as MP3s. Returns list of paths (in order).
    
    Args:
        engine: 'supertonic' (local, high quality) or 'edge-tts' (cloud fallback)
    """
    audio_dir.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []

    for block in package.narration:
        out = audio_dir / f"vo_{block.label}.mp3"
        if out.exists() and out.stat().st_size > 0:
            print(f"  ✓  {block.label} (cached)")
            paths.append(str(out))
            continue

        print(f"  🎙️  Generating VO {block.label}: {block.text[:60]}…")
        if engine == "supertonic":
            ok = _generate_vo_block_supertonic(block.text, out, voice)
            if not ok:
                print("  ↩️  Falling back to edge-tts")
                ok = asyncio.run(_generate_vo_block_edge(block.text, out, voice))
        else:
            ok = asyncio.run(_generate_vo_block_edge(block.text, out, voice))
        if ok:
            paths.append(str(out))
        else:
            paths.append("")   # placeholder — section will be silent

    return paths


def concatenate_narration(vo_paths: list[str], output_mp3: Path) -> bool:
    """Concatenate all VO blocks into a single audio file."""
    valid = [p for p in vo_paths if p and Path(p).exists()]
    if not valid:
        return False
    if len(valid) == 1:
        import shutil
        shutil.copy(valid[0], output_mp3)
        return True

    list_file = output_mp3.parent / "vo_list.txt"
    list_file.write_text("\n".join(f"file '{p}'" for p in valid), encoding="utf-8")
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(list_file), "-c", "copy", str(output_mp3),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        return output_mp3.exists()
    except Exception as e:
        print(f"  ⚠️  VO concat failed: {e}")
        return False


# ── Music via Pixabay (free) ──────────────────────────────────────────────────

def fetch_background_music(assets_dir: Path, genre: str = "ambient documentary") -> Optional[str]:
    """Download a free music track from Pixabay."""
    try:
        from tools.audio.pixabay_music import PixabayMusic
    except ImportError:
        return None

    music_dir = assets_dir / "music"
    music_dir.mkdir(parents=True, exist_ok=True)
    tool = PixabayMusic()
    result = tool.execute({
        "query": genre,
        "mood": "dark",
        "output_path": str(music_dir / "bg_music.mp3"),
    })
    if result.success and result.data:
        path = result.data.get("output") or result.data.get("path") or (result.artifacts[0] if result.artifacts else None)
        if path and Path(path).exists():
            return path
    return None


# ── Final audio mix ───────────────────────────────────────────────────────────

def mix_audio(vo_path: str, music_path: Optional[str], output_path: str, video_duration: float) -> bool:
    """Mix narration + music bed into a single audio track."""
    try:
        from tools.audio.audio_mixer import AudioMixer
    except ImportError:
        return False

    if not music_path:
        # No music — just copy VO
        import shutil
        shutil.copy(vo_path, output_path)
        return True

    tool = AudioMixer()
    result = tool.execute({
        "operation": "full_mix",
        "narration_path": vo_path,
        "music_path": music_path,
        "output_path": output_path,
        "music_volume": 0.12,   # -18 dB under VO
        "target_duration": video_duration,
        "normalize": True,
    })
    if result.success:
        return True

    # Fallback: manual ffmpeg duck mix
    cmd = [
        "ffmpeg", "-y",
        "-i", vo_path,
        "-stream_loop", "-1", "-i", music_path,
        "-filter_complex",
        "[1:a]volume=0.12[music];[0:a][music]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map", "[aout]",
        "-t", str(video_duration),
        "-c:a", "aac", "-b:a", "192k",
        output_path,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        return Path(output_path).exists()
    except Exception:
        return False


# ── Video assembly ────────────────────────────────────────────────────────────

def stitch_clips(trimmed_clips: list[str], output_path: str) -> bool:
    """Stitch all trimmed clips into a single silent video."""
    try:
        from tools.video.video_stitch import VideoStitch
        tool = VideoStitch()
        result = tool.execute({
            "operation": "stitch",
            "clips": trimmed_clips,
            "output_path": output_path,
            "transition": "cut",
            "auto_normalize": True,
            "target_resolution": "1920x1080",
            "target_fps": 30,
        })
        if result.success and Path(output_path).exists():
            return True
        if not result.success:
            print(f"  ⚠️  VideoStitch: {result.error}, falling back to ffmpeg concat")
    except Exception as e:
        print(f"  ⚠️  VideoStitch error: {e}, falling back to ffmpeg concat")

    # FFmpeg concat fallback
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        f.write("\n".join(f"file '{p}'" for p in trimmed_clips))
        list_path = f.name
    cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", list_path, "-c", "copy", output_path,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
        return Path(output_path).exists()
    except Exception as e:
        print(f"  ❌  stitch fallback failed: {e}")
        return False


def mux_audio_video(video_path: str, audio_path: str, output_path: str) -> bool:
    """Mux separate video and audio streams into the final MP4."""
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", audio_path,
        "-map", "0:v", "-map", "1:a",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        output_path,
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
        return Path(output_path).exists()
    except subprocess.CalledProcessError as e:
        print(f"  ❌  mux failed: {e.stderr.decode()[-300:]}")
        return False


# ── Main entry point ──────────────────────────────────────────────────────────

def generate_episode(
    package_path: str | Path,
    output_path: str | Path,
    voice: str = "en-US-GuyNeural",
    fetch_music: bool = True,
    assets_dir: Optional[str | Path] = None,
    engine: str = "supertonic",
) -> dict:
    """
    Full pipeline: parse production package → fetch clips → generate VO →
    mix audio → stitch video → mux → return output path.

    Returns a dict with keys: output, assets_dir, shots_total, shots_fetched,
    narration_blocks, duration_estimate_sec.
    """
    package_path = Path(package_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if assets_dir is None:
        assets_dir = _DEFAULT_ASSETS_DIR / package_path.stem
    assets_dir = Path(assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n🎬  Project Earth — OpenMontage Generator")
    print(f"   Package : {package_path.name}")
    print(f"   Output  : {output_path}")
    print(f"   Assets  : {assets_dir}\n")

    # 1. Parse
    print("📋  Parsing production package…")
    pkg = parse_production_package(package_path)
    print(f"    {len(pkg.shots)} shots · {len(pkg.narration)} narration blocks")

    # 2. Fetch stock footage
    print("\n🎥  Fetching stock footage from Pexels…")
    clips_dir = assets_dir / "clips"
    clips_dir.mkdir(exist_ok=True)
    trimmed_dir = assets_dir / "trimmed"
    trimmed_dir.mkdir(exist_ok=True)

    trimmed_clips: list[str] = []
    shots_fetched = 0

    for shot in pkg.shots:
        trimmed_out = str(trimmed_dir / f"shot_{shot.number:02d}.mp4")

        if Path(trimmed_out).exists():
            print(f"  ✓  Shot {shot.number:02d} (cached)")
            trimmed_clips.append(trimmed_out)
            shots_fetched += 1
            continue

        print(f"  🔍  Shot {shot.number:02d}/{len(pkg.shots)} — '{shot.pexels_query}' ({shot.duration_sec}s)")
        raw_clip = _fetch_clip(shot, clips_dir)

        if raw_clip:
            ok = _trim_clip(raw_clip, shot.duration_sec, trimmed_out)
            if ok:
                trimmed_clips.append(trimmed_out)
                shots_fetched += 1
            else:
                print(f"  ⚠️  Shot {shot.number:02d}: trim failed, skipping")
        else:
            print(f"  ⚠️  Shot {shot.number:02d}: no clip found for '{shot.pexels_query}'")

    if not trimmed_clips:
        return {"error": "No clips fetched — check PEXELS_API_KEY in OpenMontage/.env"}

    # 3. Stitch clips
    print(f"\n✂️   Stitching {len(trimmed_clips)} clips…")
    silent_video = str(assets_dir / "silent_video.mp4")
    ok = stitch_clips(trimmed_clips, silent_video)
    if not ok:
        return {"error": "Video stitch failed"}

    # Measure video duration
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", silent_video],
        capture_output=True, text=True
    )
    video_dur = float(probe.stdout.strip()) if probe.stdout.strip() else sum(s.duration_sec for s in pkg.shots)

    # 4. Generate VO narration
    print("\n🎙️   Generating voiceover narration…")
    audio_dir = assets_dir / "audio"
    vo_paths = generate_narration(pkg, audio_dir, voice=voice, engine=engine)
    full_vo = str(audio_dir / "vo_full.mp3")
    ok = concatenate_narration(vo_paths, Path(full_vo))
    if not ok:
        print("  ⚠️  VO generation failed — output will be silent")
        full_vo = None

    # 5. Fetch background music (optional)
    music_path: Optional[str] = None
    if fetch_music:
        print("\n🎵  Fetching background music…")
        music_path = fetch_background_music(assets_dir)
        if music_path:
            print(f"  ✓  Music: {Path(music_path).name}")
        else:
            print("  ⚠️  No music fetched (no PIXABAY_API_KEY or API error) — VO only")

    # 6. Mix audio
    mixed_audio: Optional[str] = None
    if full_vo:
        print("\n🔊  Mixing audio…")
        mixed_audio = str(assets_dir / "audio" / "mixed.aac")
        ok = mix_audio(full_vo, music_path, mixed_audio, video_dur)
        if not ok:
            mixed_audio = full_vo   # fall back to raw VO

    # 7. Mux audio + video
    print(f"\n📦  Muxing final video → {output_path.name}…")
    if mixed_audio:
        ok = mux_audio_video(silent_video, mixed_audio, str(output_path))
    else:
        import shutil
        shutil.copy(silent_video, str(output_path))
        ok = True

    if ok and output_path.exists():
        size_mb = output_path.stat().st_size / (1024 * 1024)
        print(f"\n✅  Done! {output_path} ({size_mb:.1f} MB, ~{video_dur:.0f}s)")
    else:
        print("\n❌  Final mux failed")

    return {
        "output": str(output_path) if ok else None,
        "assets_dir": str(assets_dir),
        "shots_total": len(pkg.shots),
        "shots_fetched": shots_fetched,
        "narration_blocks": len(vo_paths),
        "duration_estimate_sec": video_dur,
        "title": pkg.title,
    }
