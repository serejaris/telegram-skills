#!/usr/bin/env python3
"""TTS character alignment -> mouth keyframes for a lip-synced character.

Input: JSON with characters, character_start_times_seconds, character_end_times_seconds
(ElevenLabs /with-timestamps `alignment`). Output: JSON list of [t, open, spread], both 0..1,
t in seconds of the final video (shifted by --offset). Interpolate between keys in the scene.

  python3 visemes.py alignment.json --offset 0.45 > mouth.json
"""
import argparse
import json
import sys

REST = (0.0, 0.4)
GROUPS = [
    ("аяa", (0.9, 0.5)),
    ("оёo", (0.7, 0.2)),
    ("уюuw", (0.35, 0.0)),
    ("эеe", (0.6, 0.8)),
    ("иыiy", (0.35, 0.9)),
    ("мбпmbp", (0.0, 0.4)),
    ("вфvf", (0.08, 0.5)),
    ("зсцжшщчzscjx", (0.08, 0.9)),
]
SHAPES = {ch: shape for chars, shape in GROUPS for ch in chars}


def shape_of(ch):
    c = ch.lower()
    if c in SHAPES:
        return SHAPES[c]
    return (0.25, 0.6) if c.isalpha() else REST


def keys_from_alignment(al, offset=0.0, lead=0.04):
    chars = al["characters"]
    starts = al["character_start_times_seconds"]
    ends = al["character_end_times_seconds"]
    if not (len(chars) == len(starts) == len(ends)):
        raise ValueError("alignment arrays differ in length")
    spoken = [i for i, c in enumerate(chars) if c.isalpha()]
    if not spoken:
        return [[round(offset, 3), *REST]]
    keys = [[max(0.0, starts[spoken[0]] + offset - lead - 0.08), *REST]]
    for i, c in enumerate(chars):
        if not c.isalpha():
            continue
        t = starts[i] + (ends[i] - starts[i]) * 0.4 + offset - lead
        if t > keys[-1][0]:
            keys.append([t, *shape_of(c)])
    keys.append([ends[spoken[-1]] + offset + 0.06, *REST])
    return [[round(t, 3), round(o, 3), round(s, 3)] for t, o, s in keys]


def main(argv=None):
    ap = argparse.ArgumentParser(description="TTS alignment -> mouth keyframes [t, open, spread]")
    ap.add_argument("alignment", help="JSON file; '-' reads stdin")
    ap.add_argument("--offset", type=float, default=0.0, help="seconds where the audio starts in the video")
    a = ap.parse_args(argv)
    raw = sys.stdin.read() if a.alignment == "-" else open(a.alignment, encoding="utf-8").read()
    data = json.loads(raw)
    al = data.get("normalized_alignment") or data.get("alignment") or data
    print(json.dumps(keys_from_alignment(al, a.offset)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
