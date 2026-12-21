"""Reproduce each of the nine OMC 0.3 defects and verify its 0.4 rejection."""
import copy
import unittest

from jsonschema import Draft202012Validator

from omc_validate import ROOT, load_document, validate_document


class LegacyRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = load_document(ROOT / "examples/example-phrase-0.3.omc.json")
        cls.new = load_document(ROOT / "examples/example-phrase-0.4.omc.json")
        cls.old_validator = Draft202012Validator(load_document(ROOT / "schema/0.3/schema.json"))
        cls.new_schema = load_document(ROOT / "schema/0.4/schema.json")

    def regression(self, mutation, path, schema_rejects):
        old = copy.deepcopy(self.old)
        new = copy.deepcopy(self.new)
        mutation(old)
        mutation(new)
        self.assertTrue(self.old_validator.is_valid(old), "must reproduce the historical gap")
        self.assertEqual(Draft202012Validator(self.new_schema).is_valid(new), not schema_rejects)
        errors = validate_document(new)
        self.assertTrue(any(e.startswith(path + ":") for e in errors), errors)

    def test_01_rest_with_pitch(self):
        self.regression(lambda d: d["events"][0].update(kind="rest"), "/events/0", True)

    def test_02_unpitched_with_pitch(self):
        self.regression(lambda d: d["events"][0].update(kind="unpitched"), "/events/0", True)

    def test_03_empty_untyped_event(self):
        self.regression(lambda d: d["events"][0].pop("pitch"), "/events/0", True)

    def test_04_duplicate_event_id(self):
        self.regression(lambda d: d["events"][1].update(id="e1"), "/events/1/id", False)

    def test_05_undeclared_voice(self):
        self.regression(lambda d: d["events"][0].update(voice="ghost"), "/events/0/voice", False)

    def test_06_unreduced_fraction(self):
        self.regression(lambda d: d["events"][0].update(duration=[2, 2]), "/events/0/duration", False)

    def test_07_no_initial_tempo(self):
        self.regression(lambda d: d["timeline"]["tempo"][0].update(at=[8, 1]), "/timeline/tempo/0/at", False)

    def test_08_duplicate_tempo(self):
        self.regression(lambda d: d["timeline"]["tempo"].append(copy.deepcopy(d["timeline"]["tempo"][0])), "/timeline/tempo/1/at", False)

    def test_09_conflicting_pitch_source(self):
        self.regression(lambda d: d["events"][0]["pitch"].update(midi=22), "/events/0/pitch", True)

    def test_historical_example_migrates_without_musical_changes(self):
        Draft202012Validator.check_schema(self.old_validator.schema)
        self.assertTrue(self.old_validator.is_valid(self.old))
        self.assertTrue(validate_document(self.old), "0.4 validation must not claim 0.3 conformance")
        migrated = copy.deepcopy(self.old)
        migrated["spec"] = "open-music-core/0.4"
        self.assertEqual(migrated, self.new)
        self.assertEqual(validate_document(migrated), [])

    def test_extension_namespace_has_no_trailing_newline(self):
        doc = copy.deepcopy(self.new)
        doc["extensions"]["vendor.music/1.0\n"] = {}
        self.assertTrue(validate_document(doc))

    def test_extension_contents_are_opaque(self):
        doc = copy.deepcopy(self.new)
        doc["extensions"]["vendor.music/1.0"] = {"events": {"e1": {"pitch": "C#0"}}}
        before = copy.deepcopy(doc)
        self.assertEqual(validate_document(doc), [])
        self.assertEqual(doc, before)
        self.assertEqual(doc["events"][0]["pitch"], {"step": "E", "octave": 4})


if __name__ == "__main__":
    unittest.main()
