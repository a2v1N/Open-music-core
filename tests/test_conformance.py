"""Regression tests for OMC 0.4 and preserved historical drafts."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator

from omc_validate import ROOT, load_document, validate_document


class ConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = load_document(ROOT / "examples/example-phrase-0.4.omc.json")
        cls.schema = load_document(ROOT / "schema/0.4/schema.json")

    def check(self, mutate, expected, path=None, schema_only=False):
        doc = copy.deepcopy(self.sample)
        mutate(doc)
        errors = validate_document(doc, self.schema)
        self.assertEqual(not errors, expected, errors)
        if path:
            self.assertTrue(any(error.startswith(path + ":") for error in errors), errors)
        if schema_only:
            self.assertEqual(Draft202012Validator(self.schema).is_valid(doc), expected)

    def test_current_04(self):
        Draft202012Validator.check_schema(self.schema)
        self.assertEqual(validate_document(self.sample), [])

    def test_02_unchanged_example(self):
        schema = load_document(ROOT / "schema/0.2/schema.json")
        sample = load_document(ROOT / "examples/example-phrase.omc.json")
        Draft202012Validator.check_schema(schema)
        self.assertTrue(Draft202012Validator(schema).is_valid(sample))

    def test_timing_and_schema(self):
        cases = [
            ("zero denominator", {"at": [0, 0]}),
            ("negative denominator", {"at": [0, -1]}),
            ("negative onset", {"at": [-1, 1]}),
            ("zero duration", {"duration": [0, 1]}),
            ("negative duration", {"duration": [-1, 1]}),
            ("fraction too long", {"at": [1, 2, 3]}),
            ("fraction too short", {"at": [1]}),
            ("empty id", {"id": ""}),
            ("empty voice", {"voice": ""}),
            ("bad step", {"pitch": {"step": "X", "octave": 4}}),
            ("bad octave", {"pitch": {"step": "A", "octave": 100}}),
            ("fractional alter denominator", {"pitch": {"step": "E", "octave": 4, "alter": [-1, 0]}}),
            ("contradictory MIDI", {"pitch": {"step": "E", "octave": 4, "midi": 127}}),
            ("contradictory frequency", {"pitch": {"step": "E", "octave": 4, "frequency_hz": 999}}),
            ("unexpected core field", {"velocity": 100}),
            ("non-integer time", {"at": [1.5, 2]}),
        ]
        for name, update in cases:
            with self.subTest(name=name):
                self.check(lambda d: d["events"][0].update(update), False, schema_only=True)

    def test_event_payloads(self):
        base = {"id": "event", "at": [0, 1], "duration": [1, 1]}
        pitch = {"pitch": {"step": "A", "octave": 4}}
        drum = {"unpitched": {"sound": "snare"}}
        cases = [
            ("implicit note", pitch, True),
            ("explicit note", {"kind": "note", **pitch}, True),
            ("rest", {"kind": "rest"}, True),
            ("implicit drum", drum, True),
            ("explicit drum", {"kind": "unpitched", **drum}, True),
            ("untyped empty", {}, False),
            ("empty note", {"kind": "note"}, False),
            ("empty drum", {"kind": "unpitched"}, False),
            ("rest pitch", {"kind": "rest", **pitch}, False),
            ("rest drum", {"kind": "rest", **drum}, False),
            ("drum pitch", {"kind": "unpitched", **pitch}, False),
            ("note drum", {"kind": "note", **drum}, False),
            ("dual payload", {**pitch, **drum}, False),
            ("empty sound", {"unpitched": {"sound": ""}}, False),
        ]
        for name, payload, expected in cases:
            with self.subTest(name=name):
                self.check(lambda d: d.update(events=[{**base, **payload}]), expected, schema_only=True)

    def test_referential_integrity(self):
        cases = [
            (lambda d: d["events"][1].update(id=d["events"][0]["id"]), "/events/1/id"),
            (lambda d: d["voices"].append(dict(d["voices"][0])), "/voices/1/id"),
            (lambda d: d["events"][0].update(voice="ghost"), "/events/0/voice"),
            (lambda d: d.pop("voices"), "/events/0/voice"),
        ]
        for change, path in cases:
            with self.subTest(path=path):
                self.check(change, False, path)
        # Anonymous events remain legal; no voice inference is performed.
        self.check(lambda d: d["events"][0].pop("voice"), True)

    def test_exact_fractions(self):
        cases = [
            (lambda d: d["events"][0].update(at=[0, 2]), "/events/0/at"),
            (lambda d: d["events"][0].update(duration=[2, 2]), "/events/0/duration"),
            (lambda d: d["events"][0]["pitch"].update(alter=[-2, 4]), "/events/0/pitch/alter"),
            (lambda d: d["timeline"]["tempo"][0].update(bpm=[180, 2]), "/timeline/tempo/0/bpm"),
            (lambda d: d["timeline"]["tempo"][0].update(beat=[2, 2]), "/timeline/tempo/0/beat"),
        ]
        for change, path in cases:
            with self.subTest(path=path):
                self.check(change, False, path)
        self.check(lambda d: d["events"][0].update(at=[1, 7], duration=[2, 7]), True)
        self.check(lambda d: d["events"][0]["pitch"].update(alter=[-1, 2]), True)

    def test_timeline(self):
        self.check(lambda d: d["timeline"]["tempo"][0].update(at=[1, 1]), False, "/timeline/tempo/0/at")
        self.check(lambda d: d["timeline"]["meter"][0].update(at=[1, 1]), False, "/timeline/meter/0/at")
        self.check(lambda d: d["timeline"]["tempo"].append({"at": [0, 1], "bpm": [120, 1], "beat": [1, 1]}), False, "/timeline/tempo/1/at")
        self.check(lambda d: d["timeline"]["meter"].append({"at": [0, 1], "numerator": 3, "denominator": 4}), False, "/timeline/meter/1/at")
        self.check(lambda d: d["timeline"]["key_signature"].append({"at": [0, 1], "fifths": 1}), False, "/timeline/key_signature/1/at")
        self.check(lambda d: d["timeline"]["tempo"].extend([
            {"at": [2, 1], "bpm": [120, 1], "beat": [1, 1]},
            {"at": [1, 1], "bpm": [100, 1], "beat": [1, 1]},
        ]), False, "/timeline/tempo/2/at")
        self.check(lambda d: d["timeline"]["tempo"].append({"at": [2, 1], "bpm": [120, 1], "beat": [3, 2]}), True)
        self.check(lambda d: d["timeline"]["key_signature"][0].update(at=[3, 1]), True)
        self.check(lambda d: d["timeline"].pop("key_signature"), True)

    def test_extensions_and_shape(self):
        self.check(lambda d: d["extensions"].update({"other.vendor/1.0": {"whatever": [1, 2]}}), True)
        self.check(lambda d: d["extensions"].update({"bad": {}}), False, schema_only=True)
        self.check(lambda d: d["extensions"].update({"other.vendor/1.0": 42}), False, schema_only=True)
        self.check(lambda d: d.update(events=12), False, schema_only=True)
        self.check(lambda d: d.update(unknown=12), False, schema_only=True)
        self.check(lambda d: d["timeline"]["tempo"][0].update(midi=1), False, schema_only=True)
        self.check(lambda d: d["voices"][0].update(volume=1), False, schema_only=True)

    def test_parser_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.json"
            for content in ['{"spec":"a","spec":"b"}', '{"bad": NaN}', '{"bad": Infinity}']:
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_document(path)
            path.write_text(json.dumps(self.sample).replace('"duration": [1, 1]', '"duration": [1.0, 1]'), encoding="utf-8")
            self.assertEqual(validate_document(load_document(path)), [])
            path.write_text(json.dumps(self.sample).replace('"at": [0, 1]', '"at": [9007199254740993.0, 1]', 1), encoding="utf-8")
            self.assertEqual(int(load_document(path)["timeline"]["meter"][0]["at"][0]), 9007199254740993)
            path.write_text("not JSON", encoding="utf-8")
            bad = subprocess.run([sys.executable, str(ROOT / "omc_validate.py"), str(path)], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("INVALID", bad.stderr)
            good = subprocess.run([sys.executable, str(ROOT / "omc_validate.py"), str(ROOT / "examples/example-phrase-0.4.omc.json")], capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn("VALID", good.stdout)

    def test_overlapping_voices_are_legal(self):
        def add(d):
            d["voices"].append({"id": "v2"})
            d["events"].append({**d["events"][0], "id": "overlap", "voice": "v2"})
        self.check(add, True)


if __name__ == "__main__":
    unittest.main()
