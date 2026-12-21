#!/usr/bin/env python3
"""Offline check of a Telegram round video message (video note) file.

Stdlib only; reads streams with ffprobe. Prints one JSON line per file, exit 1 on any error.

  python3 check_video_note.py note.mp4 [more.mp4 ...]
"""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

MAX_SIDE = 640
MAX_SECONDS = 60.0
MAX_BYTES = 12_582_912


def check_probe(probe, size_bytes=None, moov_first=None):
    errors, warnings = [], []
    streams = probe.get("streams") or []
    fmt = probe.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    side = None
    if "mp4" not in (fmt.get("format_name") or "").split(","):
        errors.append(f"container {fmt.get('format_name')!r}: need mp4")
    if video is None:
        errors.append("no video stream")
    else:
        w, h = int(video.get("width") or 0), int(video.get("height") or 0)
        if video.get("codec_name") != "h264":
            errors.append(f"video codec {video.get('codec_name')!r}: need h264")
        if video.get("pix_fmt") != "yuv420p":
            errors.append(f"pixel format {video.get('pix_fmt')!r}: need yuv420p")
        if w != h:
            errors.append(f"{w}x{h}: need square")
        elif not 0 < w <= MAX_SIDE or w % 2:
            errors.append(f"side {w}: need even, up to {MAX_SIDE}")
        else:
            side = w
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
        warnings.append("silent: a user account sends it with nosound_video=True")
    size = size_bytes if size_bytes is not None else int(fmt.get("size") or 0) or None
    if size and size > MAX_BYTES:
        errors.append(f"{size} bytes: need up to {MAX_BYTES}")
    if moov_first is False:
        warnings.append("moov after mdat: playback waits for the whole file; encode with -movflags +faststart")
    return {"ok": not errors, "side": side, "duration": duration, "audio": bool(audio),
            "bytes": size, "errors": errors, "warnings": warnings}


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
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                         capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise RuntimeError(out.stderr.strip() or "ffprobe failed")
    return json.loads(out.stdout)


def check_file(path, probe=None):
    p = Path(path)
    try:
        result = check_probe((probe or probe_file)(p), p.stat().st_size, moov_before_mdat(p))
    except (OSError, RuntimeError, ValueError) as e:
        result = {"ok": False, "errors": [str(e)], "warnings": []}
    return {"file": str(p), **result}


def main(argv=None):
    files = sys.argv[1:] if argv is None else argv
    if not files:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    bad = False
    for f in files:
        r = check_file(f)
        print(json.dumps(r, ensure_ascii=False))
        bad = bad or not r["ok"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
