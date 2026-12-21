"""The cross-model test: its page is current, and its checker tells right from wrong."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

from omc_validate import ROOT

HERE = ROOT / "benchmark/crossmodel"


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


build, check = module("build"), module("check")


def perfect():
    expected = json.loads((HERE / "expected.json").read_text())
    keep = ("event", "start", "end", "hz", "level", "glide_to_hz", "curve", "vibrato")
    return dict(model="reference", tools="code", unclear=[], document=expected["written"]["document"],
                plans={k: [{f: n[f] for f in keep if f in n} for n in expected[k]["plan"]] for k in ("piece-1", "piece-2", "piece-3")})


class CrossModel(unittest.TestCase):
    def test_page_and_answers_are_current(self):
        page, expected = build.build()
        self.assertEqual(page, (HERE / "page-for-models.md").read_text())
        self.assertEqual(json.loads(json.dumps(expected)), json.loads((HERE / "expected.json").read_text()))
        for text in ("SPEC.md", "PRODUCTION.md", "extensions/README.md"):
            self.assertIn((ROOT / text).read_text(), page)

    def test_page_does_not_give_the_answers(self):
        page = (HERE / "page-for-models.md").read_text()
        self.assertNotIn("662.25", page)
        self.assertNotIn('"id": "written"', page)

    def test_right_answer_scores_full(self):
        result = check.score(check.read_answer("Here it is:\n```json\n" + json.dumps(perfect()) + "\n```\nDone."))
        self.assertEqual((result["sounds_right"], result["sounds"]), (23, 23))
        self.assertTrue(result["document_passed"])

    def test_small_differences_within_tolerance_pass(self):
        answer = perfect()
        note = answer["plans"]["piece-1"][0]
        note.update(start=note["start"] + 0.0009, hz=note["hz"] * 2 ** (0.9 / 1200), level=[note["level"][0] + 0.9, note["level"][1]])
        self.assertEqual(check.score(answer)["sounds_right"], 23)

    def test_wrong_answers_are_caught(self):
        cases = {
            "a frequency two cents off": lambda a: a["plans"]["piece-2"][0].update(hz=268 * 2 ** (2 / 1200)),
            "an end two milliseconds late": lambda a: a["plans"]["piece-1"][-1].update(end=5.002),
            "a missing vibrato": lambda a: a["plans"]["piece-3"][0].pop("vibrato"),
            "a curve point moved": lambda a: a["plans"]["piece-3"][2]["curve"][1].__setitem__(1, -140),
            "a missing sound": lambda a: a["plans"]["piece-1"].pop(),
            "a level off by two": lambda a: a["plans"]["piece-1"][2]["level"].__setitem__(0, 92.4),
        }
        for name, change in cases.items():
            with self.subTest(name):
                answer = perfect()
                change(answer)
                self.assertEqual(check.score(answer)["sounds_right"], 22)

    def test_written_score_is_judged_by_its_sound(self):
        answer = perfect()
        for event in answer["document"]["events"]:
            event["id"] = "x-" + event["id"]
        for name, body in answer["document"]["extensions"].items():
            for key in ("events", "vibrato", "curves"):
                if key in body:
                    body[key] = {"x-" + k: v for k, v in body[key].items()}
        self.assertTrue(check.score(answer)["document_passed"])
        for change in (lambda d: d["extensions"]["omc.tuning/0.2"]["scales"]["five"]["degrees"].update(c=[490, 1]),
                       lambda d: d["timeline"]["meter"].pop(),
                       lambda d: d["extensions"].pop("omc.instruments/0.1"),
                       lambda d: d["events"].pop(),
                       lambda d: d.update(spec="open-music-core/0.5")):
            broken = copy.deepcopy(answer)
            change(broken["document"])
            self.assertFalse(check.score(broken)["document_passed"])

    def test_unreadable_answer(self):
        with self.assertRaises(ValueError):
            check.read_answer("I cannot do this.")
        self.assertFalse(check.score({"plans": "none"})["document_passed"])


if __name__ == "__main__":
    unittest.main()
