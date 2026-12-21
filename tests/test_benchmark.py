"""The benchmark must be fair: one music, three spellings, one answer key."""
from fractions import Fraction as F
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmark"))
import bench
from omc_interop.musicxml import import_musicxml


class Benchmark(unittest.TestCase):
    def test_formats_describe_the_generated_notes(self):
        for seed in range(15):
            (piece, _), = bench.build(seed, 1)
            want = sorted((piece["bar"] * b + at, d, bench.name(p)) for ns in piece["voices"].values() for b, at, d, p in ns if p)
            for doc in (json.loads(bench.omc_text(piece)), import_musicxml(bench.text_for(piece, "musicxml").encode())[0]):
                got = sorted((F(*e["at"]), F(*e["duration"]), bench.name((e["pitch"]["step"], e["pitch"]["octave"], e["pitch"].get("alter", [0])[0])))
                             for e in doc["events"] if "pitch" in e)
                self.assertEqual(got, want)

    def test_reproducible_with_same_questions_per_format(self):
        self.assertEqual(bench.build(3, 2), bench.build(3, 2))
        items = bench.build(3, 2)
        tails = {f: [line for line in bench.prompt(items, f).splitlines() if line[:2] in ("1.", "2.")] for f in bench.FORMATS}
        self.assertEqual(len(tails["omc"]), 16)
        self.assertTrue(tails["omc"] == tails["abc"] == tails["musicxml"])

    def test_abc_spelling(self):
        notes = [(0, F(0), F(1), ("F", 4, 1)), (0, F(1), F(1), ("F", 5, 0)), (0, F(2), F(1), ("F", 4, 1)), (0, F(3), F(1), ("B", 3, 0))]
        piece = dict(id="p-1", meter=(4, 4), fifths=1, bar=F(4), voices={"v1": notes})
        self.assertIn("F4 =f4 ^F4 B,4", bench.abc_text(piece))

    def test_answer_normalisation(self):
        for given, answer in (("f#4", "F#4"), ("B♭3", "Bb3"), ("7 / 2", "7/2"), ("3.5", "7/2"), ("+4", "4"), ("Rest", "rest")):
            self.assertEqual(bench.normalise(given), bench.normalise(answer))
        self.assertNotEqual(bench.normalise("A#3"), bench.normalise("Bb3"))
        self.assertNotEqual(bench.normalise("unknown"), bench.normalise("0"))


if __name__ == "__main__":
    unittest.main()
