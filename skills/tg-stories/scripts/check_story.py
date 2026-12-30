#!/usr/bin/env python3
"""Offline check of a Telegram video Story file.

Stdlib only; reads streams with ffprobe. Prints one JSON line per file, exit 1 on any error.

  python3 check_story.py story_1.mp4 [story_2.mp4 ...]
  python3 check_story.py --bot-api story_1.mp4
"""
import argparse
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

EXPECTED_WIDTH = 720
EXPECTED_HEIGHT = 1280
MAX_SECONDS = 60.0
MTPROTO_MAX_BYTES = 10 * 1024 * 1024
BOT_API_MAX_BYTES = 30 * 1024 * 1024


def _parse_fps(rate_str):
    if not rate_str or rate_str == "0/0":
        return None
    try:
        if "/" in rate_str:
            num, den = rate_str.split("/", 1)
            d = float(den)
            return float(num) / d if d else None
        return float(rate_str)
    except ValueError:
        return None


def check_probe(probe, size_bytes=None, moov_first=None, max_bytes=MTPROTO_MAX_BYTES):
    errors, warnings = [], []
    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}
    video = next(
        (s for s in streams if s.get("codec_type") == "video"
         and not (s.get("disposition") or {}).get("attached_pic")),
        None,
    )
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    width = height = None

    if "mp4" not in (fmt.get("format_name") or "").split(","):
        errors.append(f"container {fmt.get('format_name')!r}: need mp4")

    if video is None:
        errors.append("no video stream")
    else:
        w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        width, height = w, h
        if video.get("codec_name") != "hevc":
            errors.append(f"video codec {video.get('codec_name')!r}: need hevc (libx265)")
        tag = video.get("codec_tag_string")
        if tag and tag != "hvc1":
            errors.append(f"codec tag {tag!r}: need 'hvc1' (-tag:v hvc1)")
        if video.get("pix_fmt") != "yuv420p":
            errors.append(f"pixel format {video.get('pix_fmt')!r}: need yuv420p")
        if (w, h) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
            errors.append(f"{w}x{h}: need {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}")
        fps = _parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate"))
        if fps is not None and abs(fps - 30.0) > 0.5:
            warnings.append(f"fps {fps:.2f}: Telegram stories expect 30 fps")
        sar = video.get("sample_aspect_ratio")
        if sar and sar not in ("1:1", "N/A"):
            warnings.append(f"sample_aspect_ratio {sar!r}: encode with setsar=1")

    try:
        duration = float(fmt.get("duration"))
    except (TypeError, ValueError):
        duration = None
    if duration is None or not 0 < duration <= MAX_SECONDS:
        errors.append(f"duration {fmt.get('duration')!r}: need above 0, up to {MAX_SECONDS:g} s")
        duration = None

    for a in audio:
        if a.get("codec_name") != "aac":
            errors.append(f"audio codec {a.get('codec_name')!r}: need aac")
    if not audio:
        warnings.append("silent story video (no audio stream)")

    size = size_bytes if size_bytes is not None else int(fmt.get("size") or 0) or None
    if size and size > max_bytes:
        hint = " (Telethon >10 MiB uses InputFileBig and fails with MEDIA_FILE_INVALID)" if max_bytes == MTPROTO_MAX_BYTES else ""
        errors.append(f"{size} bytes: need up to {max_bytes}{hint}")

    if moov_first is False:
        warnings.append("moov after mdat: encode with -movflags +faststart")

    return {
        "ok": not errors,
        "width": width,
        "height": height,
        "duration": duration,
        "audio": bool(audio),
        "bytes": size,
        "errors": errors,
        "warnings": warnings,
    }


def moov_before_mdat(path):
    with open(path, "rb") as f:
        while True:
            head = f.read(8)
            if len(head) < 8:
                return None
            size, kind = struct.unpack(">I4s", head)
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if size == 1:
                big = f.read(8)
                if len(big) < 8:
                    return None
                skip = struct.unpack(">Q", big)[0] - 16
            else:
                skip = size - 8
            if size == 0 or skip < 0:
                return None
            f.seek(skip, 1)


def probe_file(path):
    if shutil.which("ffprobe") is None:
        raise RuntimeError("ffprobe not in PATH: install ffmpeg")
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    if out.returncode:
        raise RuntimeError(out.stderr.strip() or "ffprobe failed")
    return json.loads(out.stdout)


def check_file(path, probe=None, max_bytes=MTPROTO_MAX_BYTES):
    p = Path(path)
    try:
        result = check_probe((probe or probe_file)(p), p.stat().st_size, moov_before_mdat(p), max_bytes=max_bytes)
    except (OSError, RuntimeError, ValueError) as e:
        result = {"ok": False, "errors": [str(e)], "warnings": []}
    return {"file": str(p), **result}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Offline check of Telegram video Story files.")
    ap.add_argument("--bot-api", action="store_true", help="Allow up to 30 MB (Bot API postStory) instead of 10 MiB (MTProto/Telethon)")
    ap.add_argument("files", nargs="+")
    args = ap.parse_args(argv)
    max_bytes = BOT_API_MAX_BYTES if args.bot_api else MTPROTO_MAX_BYTES
    bad = False
    for f in args.files:
        r = check_file(f, max_bytes=max_bytes)
        print(json.dumps(r, ensure_ascii=False))
        bad = bad or not r["ok"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
