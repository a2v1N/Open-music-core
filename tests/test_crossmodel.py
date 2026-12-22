"""The cross-model test: its page is current, and its checker tells right from wrong."""
import copy
import importlib.util
import json
import unittest

from omc_validate import ROOT

HERE = ROOT / "benchmark/crossmodel"


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


build, check = module("build"), module("check")
EXPECTED = json.loads((HERE / "expected.json").read_text())
KEEP = ("event", "start", "end", "hz", "sound", "level", "glide_to_hz", "curve", "vibrato", "level_curve")
TOTAL = sum(len(EXPECTED[k]["plan"]) for k in ("piece-1", "piece-2", "piece-3"))


def solo(*degrees):
    """Piece 3 with its passage `solo` filled by the given (degree, register) pairs, one quarter note each."""
    played = copy.deepcopy(EXPECTED["piece-3"]["document"])
    for i, (degree, register) in enumerate(degrees):
        played["events"].append(dict(id=f"solo-{i}", voice="flute", kind="note", at=[2 + i, 1], duration=[1, 1], pitch=dict(scale="raga", degree=degree, octave=register)))
    body = played["extensions"]["omc.open/0.1"]
    body["passages"] = [p for p in body["passages"] if p["id"] != "solo"]
    return played


def perfect():
    return dict(model="reference", tools="code", unclear=[], document=copy.deepcopy(EXPECTED["written"]["document"]),
                played=solo(("P", 0), ("D", 0), ("N", 0), ("S", 1)),
                open={"piece-3": [{k: copy.deepcopy(v) for k, v in e.items() if k != "instruction"} for e in EXPECTED["piece-3"]["open"]]},
                plans={k: [{f: copy.deepcopy(n[f]) for f in KEEP if f in n} for n in EXPECTED[k]["plan"]] for k in ("piece-1", "piece-2", "piece-3")})


class CrossModel(unittest.TestCase):
    def test_page_and_answers_are_current(self):
        page, expected = build.build()
        self.assertEqual(page, (HERE / "page-for-models.md").read_text())
        self.assertEqual(json.loads(json.dumps(expected)), EXPECTED)
        for text in ("SPEC.md", "PRODUCTION.md", "extensions/README.md"):
            self.assertIn((ROOT / text).read_text(), page)

    def test_page_does_not_give_the_answers(self):
        page = (HERE / "page-for-models.md").read_text()
        for number in ("391.995", "434.407", "195.445", '"id": "written"'):
            self.assertNotIn(number, page)

    def test_right_answer_scores_full(self):
        result = check.score(check.read_answer("Here it is:\n```json\n" + json.dumps(perfect()) + "\n```\nDone."))
        self.assertEqual((result["sounds_right"], result["sounds"]), (TOTAL, TOTAL))
        self.assertEqual((result["open"]["right"], result["open"]["of"]), (2, 2))
        self.assertTrue(result["document_passed"], result["document"])
        self.assertTrue(result["played_passed"], result["played"])

    def test_small_differences_within_tolerance_pass(self):
        answer = perfect()
        note = answer["plans"]["piece-1"][0]
        note.update(start=note["start"] + 0.0009, hz=note["hz"] * 2 ** (0.9 / 1200), level=[note["level"][0] + 0.9, note["level"][1]])
        self.assertEqual(check.score(answer)["sounds_right"], TOTAL)

    def test_wrong_answers_are_caught(self):
        find = lambda a, piece, event: next(n for n in a["plans"][piece] if n["event"] == event)
        cases = {
            "a frequency two cents off": lambda a: find(a, "piece-2", "bars1").update(hz=295 * 2 ** (2 / 1200)),
            "an end two milliseconds late": lambda a: find(a, "piece-1", "trumpet9").update(end=4.202),
            "an unswung start": lambda a: find(a, "piece-1", "trumpet2").update(start=0.3),
            "a missing vibrato": lambda a: find(a, "piece-2", "oud1").pop("vibrato"),
            "a curve counted from the start of the piece": lambda a: find(a, "piece-2", "bars5")["curve"][0].__setitem__(0, 9.333333),
            "a level curve point off by two": lambda a: find(a, "piece-1", "trumpet9")["level_curve"][1].__setitem__(1, 17),
            "an accent on both ends": lambda a: find(a, "piece-1", "trumpet5")["level"].__setitem__(1, 98),
            "a missing sound": lambda a: a["plans"]["piece-3"].pop(),
        }
        for name, change in cases.items():
            with self.subTest(name):
                answer = perfect()
                change(answer)
                self.assertEqual(check.score(answer)["sounds_right"], TOTAL - 1)

    def test_open_entries_are_checked(self):
        for change in (lambda e: e[0].update(end=6.5), lambda e: e[0].update(lowest_hz=293.66), lambda e: e[1].update(sounds=["tabla-dha"]), lambda e: e.pop()):
            answer = perfect()
            change(answer["open"]["piece-3"])
            self.assertEqual(check.score(answer)["open"]["right"], 1)

    def test_written_score_is_judged_by_its_sound_and_its_statements(self):
        answer = perfect()
        for event in answer["document"]["events"]:
            event["id"] = "x-" + event["id"]
        for body in answer["document"]["extensions"].values():
            for key in ("events", "vibrato", "curves", "levels"):
                if key in body:
                    body[key] = {"x-" + k: v for k, v in body[key].items()}
        self.assertTrue(check.score(answer)["document_passed"])
        changes = (lambda d: d["extensions"]["omc.feel/0.1"]["swing"][0].update(ratio=[2, 1]),
                   lambda d: d["extensions"]["omc.form/0.1"]["spans"][1].pop("varied"),
                   lambda d: d["extensions"]["omc.open/0.1"]["passages"][0].update(highest={"step": "D", "octave": 5}),
                   lambda d: d["extensions"]["omc.inflection/0.2"]["levels"].clear(),
                   lambda d: d["extensions"].pop("omc.instruments/0.1"),
                   lambda d: d["events"].pop(),
                   lambda d: d.update(spec="open-music-core/0.5"))
        for change in changes:
            broken = copy.deepcopy(answer)
            change(broken["document"])
            self.assertFalse(check.score(broken)["document_passed"])

    def test_improvisation_is_held_to_its_limits(self):
        cases = {
            "below the range": solo(("S", 0), ("P", 0), ("D", 0), ("N", 0)),
            "too few notes": solo(("P", 0), ("D", 0)),
            "past the end": solo(("P", 0), ("D", 0), ("N", 0), ("S", 1), ("P", 0)),
            "nothing filled": copy.deepcopy(EXPECTED["piece-3"]["document"]),
        }
        for name, played in cases.items():
            with self.subTest(name):
                answer = perfect()
                answer["played"] = played
                self.assertFalse(check.score(answer)["played_passed"])
        answer = perfect()
        answer["played"]["extensions"]["omc.notation/0.1"]["dynamics"].append({"at": [2, 1], "mark": "ff", "voices": ["flute"]})
        self.assertFalse(check.score(answer)["played_passed"])
        answer = perfect()
        answer["played"]["extensions"]["omc.open/0.1"]["passages"].clear()
        self.assertFalse(check.score(answer)["played_passed"])

    def test_unreadable_answer(self):
        with self.assertRaises(ValueError):
            check.read_answer("I cannot do this.")
        result = check.score({"plans": "none"})
        self.assertFalse(result["document_passed"] or result["played_passed"])


if __name__ == "__main__":
    unittest.main()
