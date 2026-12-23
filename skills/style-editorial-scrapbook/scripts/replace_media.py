#!/usr/bin/env python3
"""
Reusable Media & Muffled-Outro Audio Swapper for Apple OS Collage / Remotion templates.

Replaces up to 8 photo slots (`portrait`, `mirror`, `cafe1`, `garden`, `cafe2`, `street`,
`carousel`, `imsg`) with EXIF-corrected high-quality JPEGs and/or processes a new audio track
with a smooth low-pass muffled outro fade (`lowpass=f=680:poles=2` + `afade=t=out:curve=qsin`),
automatically saving timestamped backups of replaced files.

Examples:
  python3 replace_media.py --project-dir ./my_template --media-dir ./new_media
  python3 replace_media.py --project-dir ./my_template --audio ./new_song.m4a --outro-fade 2.5
"""
from __future__ import annotations

import argparse
import datetime
import shutil
import subprocess
from pathlib import Path
from typing import Optional

SLOTS = ["portrait", "mirror", "cafe1", "garden", "cafe2", "street", "carousel", "imsg"]
EXTS = [".jpg", ".jpeg", ".png", ".webp"]


def find_image(media_dir: Path, slot: str) -> Optional[Path]:
    for ext in EXTS:
        p = media_dir / f"{slot}{ext}"
        if p.exists():
            return p
    return None


def backup_file(src: Path, backup_root: Path) -> None:
    backup_root.mkdir(parents=True, exist_ok=True)
    if src.exists():
        shutil.copy2(src, backup_root / src.name)


def convert_to_jpg(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageOps

        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.save(dst, "JPEG", quality=94, subsampling=0, optimize=True)
    except ImportError:
        if src.suffix.lower() in (".jpg", ".jpeg"):
            shutil.copy2(src, dst)
        else:
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-q:v", "2", str(dst)],
                check=True,
            )


def process_audio_muffled_outro(
    src_audio: Path, dst_audio: Path, fade_sec: float = 2.5, cutoff_hz: int = 680
) -> None:
    dst_audio.parent.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(src_audio),
        ],
        capture_output=True, text=True, check=True,
    )
    dur = float(probe.stdout.strip())
    st = max(0.0, dur - fade_sec)
    xfade = min(0.8, fade_sec * 0.35)
    af = (
        f"[0:a]asplit=2[dry][wet];"
        f"[wet]lowpass=f={cutoff_hz}:poles=2,afade=t=in:st={st:.3f}:d={xfade:.3f}:curve=qsin[muf];"
        f"[dry]afade=t=out:st={st:.3f}:d={xfade:.3f}:curve=qsin[dr];"
        f"[dr][muf]amix=inputs=2:normalize=0,afade=t=out:st={st:.3f}:d={fade_sec:.3f}:curve=qsin[out]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(src_audio),
            "-filter_complex", af, "-map", "[out]",
            "-c:a", "aac", "-b:a", "192k", str(dst_audio),
        ],
        check=True,
    )
    print(f"[OK] Audio processed ({dur:.2f}s, lowpass outro {fade_sec:.2f}s @ {cutoff_hz}Hz) -> {dst_audio}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Swap template media slots and/or muffled outro audio")
    ap.add_argument("--project-dir", type=Path, default=Path.cwd(), help="Template root containing remotion-studio/public")
    ap.add_argument("--media-dir", type=Path, help="Folder containing portrait/mirror/cafe1/garden/cafe2/street/carousel/imsg")
    ap.add_argument("--audio", type=Path, help="New audio file (.m4a/.mp3/.wav)")
    ap.add_argument("--outro-fade", type=float, default=2.5, help="Low-pass muffled outro fade duration (sec)")
    ap.add_argument("--cutoff", type=int, default=680, help="Low-pass filter cutoff frequency (Hz)")
    args = ap.parse_args()

    if not args.media_dir and not args.audio:
        ap.error("Provide at least --media-dir or --audio")

    base = args.project_dir.resolve()
    panels_dir = base / "remotion-studio" / "public" / "panels"
    audio_dst = base / "remotion-studio" / "public" / "audio" / "audio_muffled_outro.m4a"
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = base / "backup_media" / stamp

    if args.media_dir:
        if not args.media_dir.exists():
            raise SystemExit(f"Folder not found: {args.media_dir}")
        replaced = 0
        for slot in SLOTS:
            src = find_image(args.media_dir, slot)
            if src:
                dst = panels_dir / f"{slot}.jpg"
                backup_file(dst, backup_dir / "panels")
                convert_to_jpg(src, dst)
                print(f"[OK] {slot}.jpg <- {src.name}")
                replaced += 1
            else:
                print(f"[SKIP] Slot '{slot}' not found in {args.media_dir}")
        print(f"Replaced photo slots: {replaced}/{len(SLOTS)}")

    if args.audio:
        if not args.audio.exists():
            raise SystemExit(f"Audio not found: {args.audio}")
        backup_file(audio_dst, backup_dir / "audio")
        process_audio_muffled_outro(args.audio, audio_dst, args.outro_fade, args.cutoff)

    if backup_dir.exists():
        print(f"[BACKUP] Old assets saved to: {backup_dir}")


if __name__ == "__main__":
    main()
