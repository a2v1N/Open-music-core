"""A perfect answer must score as exact in every format, and errors must show."""
from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmark"))
import bench
import edit


def expected_of(piece):
    return Counter((v, piece["bar"] * b + at, d, bench.height(p)) for v, ns in piece["voices"].items() for b, at, d, p in ns if p)


class EditBenchmark(unittest.TestCase):
    def test_readers_agree_with_the_generator(self):
        for seed in range(8):
            piece = bench.make_piece(random.Random(seed), 1, edit.BARS)
            for fmt in bench.FORMATS:
                with self.subTest(seed=seed, fmt=fmt):
                    self.assertEqual(edit.mark(fmt, bench.text_for(piece, fmt), expected_of(piece))[0], "exact")

    def test_solutions_score_exact_and_unchanged_input_does_not(self):
        for seed in range(4):
            for kind, piece, _, expected, solution in edit.build(seed, 1):
                for fmt in bench.FORMATS:
                    with self.subTest(seed=seed, kind=kind, fmt=fmt):
                        if solution:
                            self.assertEqual(edit.mark(fmt, bench.text_for(solution, fmt), expected)[0], "exact")
                        if piece:
                            self.assertEqual(edit.mark(fmt, bench.text_for(piece, fmt), expected)[0], "silent")

    def test_transposition_accepts_any_spelling(self):
        kind, piece, text, expected, _ = edit.build(4, 1)[0]
        self.assertEqual(kind, "transpose")
        doc = json.loads(bench.omc_text(piece))
        shift = int(text.split(" by ")[1].split()[0]) * (1 if " up by " in text else -1)
        for event in doc["events"]:
            if event["voice"] == text.split(" of ")[1][:2] and "pitch" in event:
                alter = event["pitch"].get("alter", [0])[0] + shift
                event["pitch"].pop("alter", None)
                if alter:
                    event["pitch"]["alter"] = [alter, 1]
        self.assertEqual(edit.mark("omc", json.dumps(doc), expected)[0], "exact")

    def test_broken_scores_are_rejected(self):
        piece = bench.make_piece(random.Random(1), 1, 2)
        want = expected_of(piece)
        doc = json.loads(bench.omc_text(piece))
        doc["events"][1]["id"] = doc["events"][0]["id"]
        self.assertEqual(edit.mark("omc", json.dumps(doc), want)[0], "rejected")
        self.assertEqual(edit.mark("abc", bench.abc_text(piece).replace(" |", " C |", 1), want)[0], "rejected")
        self.assertEqual(edit.mark("musicxml", bench.text_for(piece, "musicxml").replace("</part>", "", 1), want)[0], "rejected")
        self.assertEqual(edit.mark("omc", "", want)[0], "missing")

    def test_abc_accidentals_and_ties(self):
        read = lambda music: edit.read_abc("M:4/4\nL:1/4\nK:G\nV:v1\n" + music)
        self.assertEqual(sorted(n[3] for n in read("F =F F ^c |")[0]), [53, 53, 54, 61])
        self.assertEqual(read("C2- C2 |")[0], Counter({("v1", F(0), F(4), 48): 1}))
        self.assertEqual(sorted(n[2] for n in read("C/ D/2 E3 |")[0]), [F(1, 2), F(1, 2), F(3)])
        # Readers disagree whether an accidental reaches other octaves; try both.
        octave, letter = read("^C c C2 |")
        self.assertNotEqual(octave, letter)
        with self.assertRaises(ValueError):
            read("C2 D |")

    def test_reply_splitting(self):
        reply = "Sure.\n=== task 1 ===\n```json\n{}\n```\n\n**=== Task 2 ===**\nX:1\n"
        self.assertEqual(edit.split_reply(reply), {1: "{}", 2: "X:1"})


if __name__ == "__main__":
    unittest.main()
