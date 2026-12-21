import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_video_note as cv


def probe(side=640, height=None, duration="3.4", vcodec="h264", pix="yuv420p", acodec="aac",
          fmt="mov,mp4,m4a,3gp,3g2,mj2"):
    streams = [{"codec_type": "video", "codec_name": vcodec, "pix_fmt": pix,
                "width": side, "height": side if height is None else height}]
    if acodec:
        streams.append({"codec_type": "audio", "codec_name": acodec})
    return {"streams": streams, "format": {"format_name": fmt, "duration": duration}}


def box(kind, payload=b""):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


class CheckProbe(unittest.TestCase):
    def test_good_note(self):
        r = cv.check_probe(probe(), 512_041, True)
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["side"], r["duration"], r["audio"], r["bytes"]), (640, 3.4, True, 512_041))
        self.assertEqual(r["warnings"], [])

    def test_shape_and_side(self):
        for p, needle in [(probe(height=360), "square"), (probe(side=642), "up to 640"),
                          (probe(side=401), "even"), (probe(side=0), "even")]:
            r = cv.check_probe(p, 1000, True)
            self.assertFalse(r["ok"])
            self.assertTrue(any(needle in e for e in r["errors"]), (needle, r["errors"]))

    def test_codecs_and_container(self):
        for p, needle in [(probe(vcodec="hevc"), "h264"), (probe(pix="yuv444p"), "yuv420p"),
                          (probe(acodec="opus"), "aac"), (probe(fmt="matroska,webm"), "mp4")]:
            r = cv.check_probe(p, 1000, True)
            self.assertFalse(r["ok"])
            self.assertTrue(any(needle in e for e in r["errors"]), (needle, r["errors"]))

    def test_duration(self):
        for d in ("60.5", "0", None, "n/a"):
            r = cv.check_probe(probe(duration=d), 1000, True)
            self.assertFalse(r["ok"], d)
            self.assertIsNone(r["duration"])
        self.assertTrue(cv.check_probe(probe(duration="60"), 1000, True)["ok"])

    def test_silent_is_ok_with_warning(self):
        r = cv.check_probe(probe(acodec=None), 1000, True)
        self.assertTrue(r["ok"])
        self.assertFalse(r["audio"])
        self.assertTrue(any("nosound_video" in w for w in r["warnings"]))

    def test_size_limit_and_faststart(self):
        self.assertFalse(cv.check_probe(probe(), cv.MAX_BYTES + 1, True)["ok"])
        r = cv.check_probe(probe(side=384), cv.MAX_BYTES, False)
        self.assertTrue(r["ok"])
        self.assertTrue(any("faststart" in w for w in r["warnings"]))

    def test_no_video_stream(self):
        r = cv.check_probe({"streams": [{"codec_type": "audio", "codec_name": "aac"}],
                            "format": {"format_name": "mov,mp4", "duration": "2"}}, 10, True)
        self.assertFalse(r["ok"])
        self.assertIn("no video stream", r["errors"])


class BoxOrder(unittest.TestCase):
    def write(self, data):
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        f.write(data)
        f.close()
        self.addCleanup(Path(f.name).unlink)
        return f.name

    def test_faststart(self):
        self.assertTrue(cv.moov_before_mdat(self.write(box(b"ftyp", b"isom") + box(b"moov", b"x") + box(b"mdat", b"yy"))))

    def test_moov_at_end(self):
        self.assertFalse(cv.moov_before_mdat(self.write(box(b"ftyp", b"isom") + box(b"mdat", b"yy") + box(b"moov"))))

    def test_64bit_box_size(self):
        free = struct.pack(">I4sQ", 1, b"free", 16 + 4) + b"abcd"
        self.assertTrue(cv.moov_before_mdat(self.write(free + box(b"moov"))))

    def test_truncated_or_garbage(self):
        self.assertIsNone(cv.moov_before_mdat(self.write(b"\x00\x00")))
        self.assertIsNone(cv.moov_before_mdat(self.write(struct.pack(">I4s", 4, b"junk") + b"rest")))


class CheckFileAndMain(unittest.TestCase):
    def setUp(self):
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        f.write(box(b"ftyp", b"isom") + box(b"moov") + box(b"mdat", b"z" * 32))
        f.close()
        self.path = f.name
        self.addCleanup(Path(f.name).unlink)

    def test_check_file_uses_probe_and_real_size(self):
        r = cv.check_file(self.path, probe=lambda p: probe(side=384))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["bytes"], Path(self.path).stat().st_size)
        self.assertEqual(r["file"], self.path)

    def test_check_file_reports_probe_failure(self):
        def broken(p):
            raise RuntimeError("ffprobe not in PATH: install ffmpeg")
        r = cv.check_file(self.path, probe=broken)
        self.assertFalse(r["ok"])
        self.assertIn("ffprobe", r["errors"][0])

    def test_main_exit_codes(self):
        original = cv.probe_file
        self.addCleanup(setattr, cv, "probe_file", original)
        out = io.StringIO()
        cv.probe_file = lambda p: probe(side=384)
        with contextlib.redirect_stdout(out):
            self.assertEqual(cv.main([self.path]), 0)
        self.assertTrue(json.loads(out.getvalue())["ok"])
        cv.probe_file = lambda p: probe(height=200)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cv.main([self.path]), 1)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cv.main([]), 2)


if __name__ == "__main__":
    unittest.main()
