"""The production profile: complete scores and one exact plan for each."""
import copy
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

from omc_interop.midi import export_midi
from omc_perform import missing, plan, registry
from omc_validate import ROOT, extension_errors, load_document, validate_document

FILES = ROOT / "conformance/production"


def load(name):
    return load_document(FILES / f"{name}.omc.json")


def by_event(document):
    return {n["event"]: n for n in plan(document)["notes"] if not n.get("grace")}


class Plans(unittest.TestCase):
    def test_published_plans(self):
        scores = sorted(FILES.glob("*.omc.json"))
        self.assertEqual(len(scores), 11)
        for path in scores:
            with self.subTest(path.name):
                expected = json.loads(Path(str(path).replace(".omc.json", ".plan.json")).read_text())
                actual = plan(load_document(path))
                self.assertEqual(actual["assumed"], [])
                self.assertEqual(json.loads(json.dumps(actual)), expected)

    # The published plans come from the program. These values were worked out from
    # the text of PRODUCTION.md by hand, so that both cannot be wrong together.
    def test_ramp_by_hand(self):
        notes = by_event(load("tempo-ramp"))
        self.assertAlmostEqual(notes["e1"]["start"], 2 * math.log(1.5), 5)
        self.assertAlmostEqual(notes["e2"]["start"], 2 * math.log(2), 5)
        self.assertAlmostEqual(notes["e3"]["start"] - notes["e2"]["start"], 0.5, 5)

    def test_fermata_by_hand(self):
        notes = by_event(load("fermata"))
        self.assertEqual({k: (n["start"], n["end"]) for k, n in notes.items()},
                         {"e0": (0, 1), "e1": (1, 3), "h": (0, 3), "l": (0, 4), "e2": (3, 4), "e3": (4, 5)})

    def test_levels_by_hand(self):
        notes = by_event(load("swell-and-accents"))
        middle = (49 + 96) / 2
        self.assertEqual([notes[f"e{i}"]["level"] for i in range(4)], [[49, middle], [middle + 10, 96], [96, 96], [112, 96]])
        self.assertEqual(notes["e1"]["end"], 1.5)

    def test_pitch_by_hand(self):
        notes = by_event(load("tuning"))
        self.assertAlmostEqual(notes["k"]["hz"], 442 * 2 ** (-60 / 1200), 5)
        self.assertAlmostEqual(notes["k2"]["hz"], 442 * 2 ** (-30 / 1200), 5)
        self.assertAlmostEqual(notes["n"]["hz"], 884, 5)
        self.assertAlmostEqual(notes["c"]["hz"], 442 * 2 ** (-9 / 12), 5)

    def test_grace_glide_and_pedal_by_hand(self):
        document = load("grace-glide-pedal")
        grace = [(n["start"], n["end"]) for n in plan(document)["notes"] if n.get("grace")]
        self.assertEqual(grace, [(0, 0.125), (0.125, 0.25), (3, 3.0625)])
        notes = by_event(document)
        self.assertEqual((notes["m"]["start"], notes["m"]["end"]), (0.25, 2))
        self.assertAlmostEqual(notes["g"]["glide_to_hz"], 440 * 2 ** (7 / 12), 5)

    def test_order_of_events_does_not_matter(self):
        document = load("fermata")
        document["events"].reverse()
        self.assertEqual(plan(document), plan(load("fermata")))


class Completeness(unittest.TestCase):
    def setUp(self):
        self.score = load_document(ROOT / "examples/shur-for-ensemble.omc.json")

    def test_example_is_ready(self):
        self.assertEqual(validate_document(self.score), [])
        self.assertEqual(extension_errors(self.score), [])
        self.assertEqual(missing(self.score), [])

    def test_each_gap_is_found(self):
        ext = "extensions"
        changes = {"instrument": lambda d: d[ext]["omc.instruments/0.1"]["voices"].pop("ney"),
                   "dynamic mark": lambda d: d[ext]["omc.notation/0.1"]["dynamics"].pop(1),
                   "reference pitch": lambda d: d[ext]["omc.tuning/0.1"].pop("reference"),
                   "sound": lambda d: [e for e in d["events"] if e["voice"] == "daf"][0]["unpitched"].update(sound="bonk"),
                   "no voice": lambda d: d["events"][0].pop("voice")}
        for text, change in changes.items():
            with self.subTest(text):
                d = copy.deepcopy(self.score)
                change(d)
                self.assertTrue(any(text in gap for gap in missing(d)), missing(d))

    def test_extension_rules(self):
        cases = [("omc.instruments/0.1", {"voices": {"ney": {"instrument": "vuvuzela"}}}),
                 ("omc.instruments/0.1", {"voices": {"ney": {"instrument": "other"}}}),
                 ("omc.instruments/0.1", {"voices": {"nobody": {"instrument": "ney"}}}),
                 ("omc.tuning/0.1", {"offsets": [{"step": "A", "cents": [1, 1]}, {"step": "A", "alter": [0, 1], "cents": [2, 1]}]}),
                 ("omc.expression/0.1", {"swells": [{"from": [1, 1], "to": [1, 1], "mark": "p"}]}),
                 ("omc.expression/0.1", {"swells": [{"from": [0, 1], "to": [2, 1], "mark": "p"}, {"from": [1, 1], "to": [3, 1], "mark": "f", "voices": ["ney"]}]}),
                 ("omc.expression/0.1", {"glides": [{"from": "daf1", "to": "ney1"}]}),
                 ("omc.expression/0.1", {"techniques": {"nothing": ["mute"]}})]
        for name, body in cases:
            with self.subTest(body=body):
                self.assertTrue(extension_errors(dict(self.score, extensions={name: body})))

    def test_instrument_list(self):
        data = registry()
        for name, item in data["instruments"].items():
            self.assertIn(item["tone"], ("sustained", "decaying"), name)
            self.assertIn(item.get("midi_program", 0), range(128))
        for item in data["sounds"].values():
            self.assertIn(item.get("midi_note", 0), range(128))


class Output(unittest.TestCase):
    def test_commands_and_sketch(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "a.wav"
            run = lambda *a: subprocess.run([sys.executable, str(ROOT / "omc_perform.py"), *map(str, a)], capture_output=True, text=True)
            score = FILES / "tuning.omc.json"
            self.assertEqual(run("check", score).returncode, 0)
            self.assertEqual(run("check", ROOT / "examples/example-phrase-0.5.omc.json").returncode, 1)
            self.assertEqual(run("wav", score, out).returncode, 0)
            with wave.open(str(out)) as sound:
                rate = sound.getframerate()
                data = struct.unpack(f"<{sound.getnframes()}h", sound.readframes(sound.getnframes()))
            # Measure the second note by its zero crossings: 884 Hz.
            part = data[int(1.2 * rate):int(1.8 * rate)]
            rising = [i for i in range(1, len(part)) if part[i - 1] < 0 <= part[i]]
            self.assertAlmostEqual((len(rising) - 1) * rate / (rising[-1] - rising[0]), 884, delta=2)
            self.assertLess(max(map(abs, data)), 32767)

    def test_midi_uses_instruments_and_marks(self):
        score = load("swell-and-accents")
        data, report = export_midi(score)
        self.assertIn(bytes([0xC0, 73]), data)  # flute
        self.assertIn(bytes([0x90, 69, 49]), data)
        self.assertIn(bytes([0x90, 69, 112]), data)
        score["extensions"]["omc.instruments/0.1"]["voices"]["a"]["instrument"] = "ney"
        self.assertIn("instrument-without-program", [n["code"] for n in export_midi(score)[1].notices])


if __name__ == "__main__":
    unittest.main()
