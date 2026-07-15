"""
CLI: Generate a YouTube episode video from a production-package Markdown file.

Usage:
  python Web_App/content_engine/scripts/generate_video.py \
      --package Web_App/content_engine/scripts/EGYPT_01_PRODUCTION_seedance_8min.md \
      --output Web_App/output/episodes/egypt_ep1.mp4

  # Specify a different voice (any edge-tts voice name):
  python ... --voice en-US-ChristopherNeural

  # Skip music download:
  python ... --no-music

  # Preview parsed shot list without generating:
  python ... --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Make the project root importable
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_PROJECT_ROOT / "Web_App"))


def cmd_generate(args: argparse.Namespace) -> None:
    from content_engine.openmontage_generator import generate_episode
    result = generate_episode(
        package_path=args.package,
        output_path=args.output,
        voice=args.voice,
        fetch_music=not args.no_music,
    )
    print(json.dumps(result, indent=2))
    if result.get("output"):
        sys.exit(0)
    else:
        sys.exit(1)


def cmd_dry_run(args: argparse.Namespace) -> None:
    from content_engine.openmontage_generator import parse_production_package
    pkg = parse_production_package(args.package)
    print(f"\n📋  '{pkg.title}'")
    print(f"   Style anchor : {pkg.style_anchor[:80]}…")
    print(f"   Shots        : {len(pkg.shots)}")
    print(f"   Narration    : {len(pkg.narration)} blocks")
    total_sec = sum(s.duration_sec for s in pkg.shots)
    print(f"   Est. duration: {total_sec // 60}m {total_sec % 60}s\n")
    print(f"{'Shot':>4}  {'Dur':>4}  {'Section':<20}  {'Pexels query':<35}  Prompt")
    print("-" * 110)
    for s in pkg.shots:
        print(f"  {s.number:>2}  {s.duration_sec:>3}s  {s.section:<20}  {s.pexels_query:<35}  {s.prompt[:50]}")
    print()
    print("Narration blocks:")
    for b in pkg.narration:
        print(f"  [{b.label}] {b.timecode:>12}  {b.text[:80]}…")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Project Earth — OpenMontage video generator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--package", "-p",
        default="Web_App/content_engine/scripts/EGYPT_01_PRODUCTION_seedance_8min.md",
        help="Path to the production-package .md file",
    )
    parser.add_argument(
        "--output", "-o",
        default="Web_App/output/episodes/egypt_ep1.mp4",
        help="Output video path",
    )
    parser.add_argument(
        "--voice",
        default="en-US-GuyNeural",
        help="edge-tts voice name (default: en-US-GuyNeural, deep male narrator)",
    )
    parser.add_argument(
        "--no-music",
        action="store_true",
        help="Skip background music download",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse and show shot list without downloading or rendering",
    )

    args = parser.parse_args()

    if args.dry_run:
        cmd_dry_run(args)
    else:
        cmd_generate(args)


if __name__ == "__main__":
    main()
