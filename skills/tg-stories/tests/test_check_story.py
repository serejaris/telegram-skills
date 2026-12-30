import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_story as cs


def _probe(**overrides):
    video = {
        "codec_type": "video",
        "codec_name": "hevc",
        "codec_tag_string": "hvc1",
        "pix_fmt": "yuv420p",
        "width": 720,
        "height": 1280,
        "avg_frame_rate": "30/1",
        "sample_aspect_ratio": "1:1",
    }
    audio = {"codec_type": "audio", "codec_name": "aac"}
    fmt = {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "54.567", "size": "8475204"}
    video.update(overrides.get("video", {}))
    fmt.update(overrides.get("fmt", {}))
    streams = []
    if overrides.get("include_video", True):
        streams.append(video)
    if overrides.get("include_audio", True):
        if "audio" in overrides:
            audio.update(overrides["audio"])
        streams.append(audio)
    return {"streams": streams, "format": fmt}


class TestCheckStory(unittest.TestCase):
    def test_valid_story_passes(self):
        r = cs.check_probe(_probe(), size_bytes=8_475_204, moov_first=True)
        self.assertTrue(r["ok"])
        self.assertEqual(r["width"], 720)
        self.assertEqual(r["height"], 1280)
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["warnings"], [])

    def test_rejects_1080x1920_h264(self):
        r = cs.check_probe(_probe(video={"codec_name": "h264", "codec_tag_string": "avc1", "width": 1080, "height": 1920}))
        self.assertFalse(r["ok"])
        joined = " ".join(r["errors"])
        self.assertIn("hevc", joined)
        self.assertIn("720x1280", joined)
        self.assertIn("hvc1", joined)

    def test_rejects_over_10mib_in_mtproto_mode_allows_in_bot_api(self):
        size = 10_771_772
        r_mt = cs.check_probe(_probe(), size_bytes=size, moov_first=True, max_bytes=cs.MTPROTO_MAX_BYTES)
        self.assertFalse(r_mt["ok"])
        self.assertIn("InputFileBig", " ".join(r_mt["errors"]))

        r_bot = cs.check_probe(_probe(), size_bytes=size, moov_first=True, max_bytes=cs.BOT_API_MAX_BYTES)
        self.assertTrue(r_bot["ok"])

    def test_rejects_over_60_seconds(self):
        r = cs.check_probe(_probe(fmt={"duration": "60.5"}))
        self.assertFalse(r["ok"])
        self.assertIn("duration", " ".join(r["errors"]))

    def test_rejects_non_aac_and_non_mp4(self):
        r = cs.check_probe(_probe(fmt={"format_name": "matroska,webm"}, audio={"codec_name": "opus"}))
        self.assertFalse(r["ok"])
        joined = " ".join(r["errors"])
        self.assertIn("mp4", joined)
        self.assertIn("aac", joined)

    def test_warns_moov_after_mdat_and_silent_and_fps(self):
        r = cs.check_probe(_probe(video={"avg_frame_rate": "24/1"}, include_audio=False), moov_first=False)
        self.assertTrue(r["ok"])
        joined = " ".join(r["warnings"])
        self.assertIn("faststart", joined)
        self.assertIn("silent", joined)
        self.assertIn("30 fps", joined)

    def test_moov_before_mdat_binary_atoms(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "fast.mp4"
            p1.write_bytes(struct.pack(">I4s", 8, b"ftyp") + struct.pack(">I4s", 8, b"moov") + struct.pack(">I4s", 8, b"mdat"))
            self.assertTrue(cs.moov_before_mdat(p1))

            p2 = Path(td) / "slow.mp4"
            p2.write_bytes(struct.pack(">I4s", 8, b"ftyp") + struct.pack(">I4s", 8, b"mdat") + struct.pack(">I4s", 8, b"moov"))
            self.assertFalse(cs.moov_before_mdat(p2))


if __name__ == "__main__":
    unittest.main()
