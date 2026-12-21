import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import visemes as vz

IZI = {
    "characters": [" ", "И", "з", "и", "!", "!", " "],
    "character_start_times_seconds": [0.0, 0.151, 0.267, 0.383, 0.592, 0.685, 0.731],
    "character_end_times_seconds": [0.151, 0.267, 0.383, 0.592, 0.685, 0.731, 1.022],
}


class Keys(unittest.TestCase):
    def test_spoken_word_with_offset(self):
        keys = vz.keys_from_alignment(IZI, offset=0.45)
        self.assertEqual(len(keys), 5)
        self.assertEqual(keys[0][1:], list(vz.REST))
        self.assertEqual([k[1:] for k in keys[1:4]], [[0.35, 0.9], [0.08, 0.9], [0.35, 0.9]])
        self.assertEqual(keys[-1][1:], list(vz.REST))
        times = [k[0] for k in keys]
        self.assertEqual(times, sorted(times))
        self.assertAlmostEqual(keys[-1][0], 0.592 + 0.45 + 0.06, places=3)
        self.assertLess(keys[1][0], 0.267 + 0.45)

    def test_latin_and_closed_lips(self):
        al = {"characters": list("Map"), "character_start_times_seconds": [0.0, 0.1, 0.2],
              "character_end_times_seconds": [0.1, 0.2, 0.3]}
        shapes = [k[1:] for k in vz.keys_from_alignment(al)[1:-1]]
        self.assertEqual(shapes, [[0.0, 0.4], [0.9, 0.5], [0.0, 0.4]])

    def test_other_consonants_and_punctuation(self):
        self.assertEqual(vz.shape_of("т"), (0.25, 0.6))
        self.assertEqual(vz.shape_of("?"), vz.REST)

    def test_silence_only(self):
        al = {"characters": [" ", "!"], "character_start_times_seconds": [0, 0.1], "character_end_times_seconds": [0.1, 0.2]}
        self.assertEqual(vz.keys_from_alignment(al, offset=1.0), [[1.0, 0.0, 0.4]])

    def test_mismatched_arrays(self):
        with self.assertRaises(ValueError):
            vz.keys_from_alignment({"characters": ["a"], "character_start_times_seconds": [],
                                    "character_end_times_seconds": [0.1]})

    def test_main_reads_wrapped_response(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"audio_base64": "", "alignment": IZI}, f, ensure_ascii=False)
        f.close()
        self.addCleanup(Path(f.name).unlink)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(vz.main([f.name, "--offset", "0.45"]), 0)
        self.assertEqual(json.loads(out.getvalue()), vz.keys_from_alignment(IZI, 0.45))


if __name__ == "__main__":
    unittest.main()
