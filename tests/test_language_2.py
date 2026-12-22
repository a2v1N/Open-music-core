"""Swing, curves of level, form, open passages, and the grammar of the text form."""
import copy
import json
import re
import unittest

from jsonschema import Draft202012Validator

from omc_canonical import content_hash
from omc_code import CodeError, compile_source, show
from omc_perform import Swing, missing, plan, realisation_errors
from omc_validate import ROOT, extension_errors, load_document, validate_document

PLANS = ROOT / "conformance/production"
CODE = ROOT / "conformance/code"


def score(name):
    return load_document(PLANS / f"{name}.omc.json")


def sounds(document):
    return {n["event"]: n for n in plan(document)["notes"]}


def broken(name, extension, change):
    document = score(name)
    change(document["extensions"][extension])
    assert validate_document(document) == []
    return " ".join(extension_errors(document))


class SwingRule(unittest.TestCase):
    # Worked out by hand from PRODUCTION.md 2.1. A quarter note lasts half a second.
    def test_two_to_one_on_eighths(self):
        n = sounds(score("swing"))
        third = 1 / 3
        self.assertEqual([(n[f"a{i}"]["start"], n[f"a{i}"]["end"]) for i in range(4)],
                         [(0, round(third, 6)), (round(third, 6), 0.5), (0.5, round(0.5 + third, 6)), (round(0.5 + third, 6), 1)])

    def test_positions_inside_the_long_unit_stretch_evenly(self):
        n = sounds(score("swing"))
        # Sixteenths at 2 and 2 1/4 share the long eighth, which lasts 2/3 of a quarter note.
        self.assertAlmostEqual(n["a4"]["end"], 1 + 1 / 6, 5)
        self.assertAlmostEqual(n["a5"]["end"], 1 + 1 / 3, 5)
        self.assertAlmostEqual(n["a6"]["start"], 1 + 1 / 3, 5)
        self.assertEqual(n["a6"]["end"], 2)

    def test_three_to_one_on_sixteenths_and_the_end_of_swing(self):
        n = sounds(score("swing"))
        self.assertEqual((n["a7"]["start"], n["a7"]["end"], n["a8"]["end"]), (4, 4.1875, 4.25))
        self.assertEqual((n["a9"]["start"], n["a9"]["end"]), (4.25, 4.5))   # a whole pair keeps its length
        self.assertEqual((n["a10"]["start"], n["a10"]["end"]), (4.5, 5))    # outside every swing

    def test_other_voices_and_levels_do_not_move(self):
        n = sounds(score("swing"))
        self.assertEqual([n[f"b{i}"]["start"] for i in range(4)], [0, 0.25, 0.5, 0.75])
        # The swell is read at the written positions 1/2, 1, 3/2 and 2 of four.
        self.assertEqual([n[f"a{i}"]["level"][0] for i in range(1, 4)], [49 + 47 / 4, 49 + 47 / 2, 49 + 47 * 3 / 4])

    def test_even_swing_changes_nothing(self):
        document = score("swing")
        document["extensions"]["omc.feel/0.1"]["swing"] = [{"from": [0, 1], "to": [8, 1], "unit": [1, 2], "ratio": [1, 1]}]
        with_swing = plan(document)["notes"]
        del document["extensions"]["omc.feel/0.1"]
        self.assertEqual(with_swing, plan(document)["notes"])

    def test_a_pair_keeps_its_length_for_any_ratio(self):
        from fractions import Fraction as F
        for ratio in ([3, 2], [5, 1], [1, 3], [7, 5]):
            swing = Swing(dict(voices=[], extensions={"omc.feel/0.1": {"swing": [{"from": [1, 1], "to": [5, 1], "unit": [1, 3], "ratio": ratio}]}}))
            r = F(*ratio)
            self.assertEqual(swing(None, F(1)), 1)
            self.assertEqual(swing(None, F(1) + F(1, 3)), 1 + F(1, 3) * 2 * r / (r + 1))
            self.assertEqual(swing(None, F(1) + F(2, 3)), 1 + F(2, 3))
            self.assertEqual(swing(None, F(5)), 5)
            positions = [swing(None, F(1) + F(k, 12)) for k in range(49)]
            self.assertEqual(positions, sorted(positions))

    def test_a_swing_for_all_voices(self):
        document = score("swing")
        document["extensions"]["omc.feel/0.1"]["swing"] = [{"from": [0, 1], "to": [2, 1], "unit": [1, 2], "ratio": [2, 1]}]
        self.assertEqual(extension_errors(document), [])
        n = sounds(document)
        self.assertAlmostEqual(n["b1"]["start"], 1 / 3, 5)
        document["events"].append(dict(id="free", kind="note", at=[1, 2], duration=[1, 2], pitch=dict(step="C", octave=4)))
        self.assertAlmostEqual(sounds(document)["free"]["start"], 1 / 3, 5)
        document["extensions"]["omc.feel/0.1"]["swing"].append({"from": [1, 1], "to": [3, 1], "unit": [1, 2], "ratio": [3, 1], "voices": ["a"]})
        self.assertIn("overlaps", " ".join(extension_errors(document)))

    def test_swing_with_a_fermata_a_grace_note_and_a_pedal(self):
        document = score("swing")
        document["extensions"]["omc.notation/0.1"]["events"] = {"a1": {"fermata": True}}
        document["extensions"]["omc.grace/0.1"] = {"groups": [{"before": "a3", "notes": [{"pitches": [{"step": "G", "octave": 4}]}]}]}
        document["extensions"]["omc.expression/0.1"]["pedal"] = [{"from": [2, 1], "to": [5, 2], "voices": ["a"]}]
        self.assertEqual(extension_errors(document), [])
        notes = plan(document)["notes"]
        n = {x["event"]: x for x in notes if not x.get("grace")}
        third = 1 / 3
        # a1 is written from 1/2 to 1 and played from 1/3 to 1/2 s; the fermata doubles it.
        self.assertAlmostEqual(n["a1"]["end"] - n["a1"]["start"], 2 * (0.5 - third), 5)
        hold = 0.5 - third
        self.assertAlmostEqual(n["a2"]["start"], 0.5 + hold, 5)
        # a4 ends inside the pedal, which lifts at the written position 5/2: played at 2 + 2/3.
        self.assertAlmostEqual(n["a4"]["end"], (2 + 2 / 3) * 0.5 + hold, 5)
        grace = next(x for x in notes if x.get("grace"))
        # a3 is played from 5/3 to 2 quarter notes, a third long: its grace note takes half of that, as 1/8 is no shorter.
        self.assertAlmostEqual(grace["end"] - grace["start"], 0.125 * 0.5, 5)
        self.assertAlmostEqual(n["a3"]["start"], grace["end"], 5)
        self.assertTrue(all(x["end"] > x["start"] for x in notes))

    def test_rules(self):
        f = "omc.feel/0.1"
        self.assertIn("whole number of pairs", broken("swing", f, lambda b: b["swing"][0].update(to=[15, 2])))
        self.assertIn("overlaps", broken("swing", f, lambda b: b["swing"][1].update({"from": [7, 1]})))
        self.assertIn("end after", broken("swing", f, lambda b: b["swing"][1].update(to=[8, 1])))
        self.assertIn("no such voice", broken("swing", f, lambda b: b["swing"][0].update(voices=["z"])))


class LevelCurves(unittest.TestCase):
    # A quarter note lasts one second.
    def test_points_count_from_the_start_of_each_sound(self):
        n = sounds(score("level-curve"))
        self.assertEqual(n["swell"]["level_curve"], [[0, -20], [2, 30], [4, -64]])
        self.assertEqual(n["roll"]["level_curve"], [[0, 0], [4, 100]])

    def test_staccato_keeps_the_written_end_level_and_the_points(self):
        n = sounds(score("level-curve"))
        self.assertEqual((n["short"]["start"], n["short"]["end"], n["short"]["level"]), (4, 5, [64, 96]))
        self.assertEqual(n["short"]["level_curve"], [[0, 0], [2, 10]])

    def test_fermata_leaves_points_in_place(self):
        n = sounds(score("level-curve"))
        self.assertEqual((n["held"]["start"], n["held"]["end"]), (6, 10))
        self.assertEqual(n["held"]["level_curve"], [[1, 0], [2, -40]])

    def test_a_note_after_a_fermata_starts_its_curves_at_zero(self):
        n = sounds(score("level-curve"))
        self.assertEqual(n["after"]["start"], 10)
        self.assertEqual(n["after"]["level_curve"], [[0, 5], [0.5, 0]])
        self.assertEqual(n["after"]["curve"], [[0, -30], [1, 0]])
        self.assertEqual(n["after"]["vibrato"]["from"], 0)

    def test_rules(self):
        i = "omc.inflection/0.2"
        self.assertIn("forward in time", broken("level-curve", i, lambda b: b["levels"]["swell"].reverse()))
        self.assertIn("past the end", broken("level-curve", i, lambda b: b["levels"]["short"][-1].update(at=[5, 2])))
        self.assertIn("between -127 and 127", broken("level-curve", i, lambda b: b["levels"]["roll"][-1].update(add=[128, 1])))
        self.assertIn("no such sounding event", broken("level-curve", i, lambda b: b["levels"].update(nobody=b["levels"]["roll"])))
        # The earlier version is still read, and knows no curves of level.
        old = score("inflection")
        self.assertIn("omc.inflection/0.1", old["extensions"])
        old["extensions"]["omc.inflection/0.1"]["levels"] = {"bend": [{"at": [0, 1], "add": [1, 1]}, {"at": [1, 1], "add": [2, 1]}]}
        self.assertNotEqual(extension_errors(old), [])


class Form(unittest.TestCase):
    def test_form_changes_no_sound(self):
        document = score("open")
        before = plan(document)
        del document["extensions"]["omc.form/0.1"]
        self.assertEqual(plan(document), before)

    def test_rules(self):
        f = "omc.form/0.1"
        add = lambda **span: lambda b: b["spans"].append(dict(dict(id="x", kind="section", **{"from": [16, 1], "to": [20, 1]}), **span))
        self.assertEqual(broken("open", f, add(returns="alap", varied=True)), "")
        self.assertEqual(broken("open", f, add(kind="phrase", **{"from": [0, 1], "to": [4, 1]})), "")   # a phrase inside a section
        self.assertIn("overlaps", broken("open", f, add(**{"from": [4, 1], "to": [12, 1]})))
        self.assertIn("duplicate", broken("open", f, add(id="alap")))
        self.assertIn("same kind", broken("open", f, add(kind="phrase", returns="alap")))
        self.assertIn("listed before", broken("open", f, add(returns="x")))
        self.assertIn("only a span that returns", broken("open", f, add(varied=True)))
        self.assertIn("end after", broken("open", f, add(to=[16, 1])))


class OpenPassages(unittest.TestCase):
    def test_plan_lists_each_passage_with_its_limits(self):
        free = {e["passage"]: e for e in plan(score("open"))["open"]}
        self.assertEqual((free["alap-solo"]["start"], free["alap-solo"]["end"]), (2, 8))
        self.assertEqual((free["alap-solo"]["lowest_hz"], free["alap-solo"]["highest_hz"]), (220, 440))
        # From position 8 a quarter note lasts half a second.
        self.assertEqual((free["gat-solo"]["start"], free["gat-solo"]["end"]), (8, 11))
        self.assertEqual((free["theka"]["voice"], free["theka"]["end"]), ("tabla", 12))
        self.assertNotIn("scale", free["theka"])

    def test_an_open_voice_must_be_ready_to_sound(self):
        document = score("open")
        marks = document["extensions"]["omc.notation/0.1"]["dynamics"]
        marks[0]["voices"] = ["sitar", "drone"]
        marks.pop()
        self.assertIn("voice tabla: no dynamic mark at or before its first sound", missing(document))
        document = score("open")
        del document["extensions"]["omc.tuning/0.2"]["scales"]
        self.assertIn("scale sargam: no tuning in omc.tuning/0.2", missing(document))
        document = score("open")
        document["extensions"]["omc.open/0.1"]["passages"][2]["sounds"].append("thud")
        self.assertTrue(any("thud" in gap for gap in missing(document)))

    def test_rules(self):
        o = "omc.open/0.1"
        self.assertIn("written inside the passage", broken("open", o, lambda b: b["passages"][0].update({"from": [1, 1]})))
        self.assertIn("overlaps another passage", broken("open", o, lambda b: b["passages"][1].update({"from": [7, 1]})))
        self.assertIn("no scale or range", broken("open", o, lambda b: b["passages"][2].update(scale="sargam")))
        self.assertIn("declares no such scale", broken("open", o, lambda b: b["passages"][1].update(scale="pelog")))
        self.assertIn("duplicate", broken("open", o, lambda b: b["passages"][1].update(id="theka")))
        self.assertIn("no such voice", broken("open", o, lambda b: b["passages"][2].update(voices=["tabla", "z"])))

    def filled(self, *events, keep=("gat-solo", "theka")):
        played = score("open")
        played["events"] += [dict(e) for e in events]
        body = played["extensions"]["omc.open/0.1"]
        body["passages"] = [p for p in body["passages"] if p["id"] in keep]
        if not body["passages"]:
            del played["extensions"]["omc.open/0.1"]
        return played

    def test_a_realisation_within_the_limits(self):
        note = lambda i, at, degree, octave=0: dict(id=i, voice="sitar", kind="note", at=at, duration=[2, 1], pitch=dict(scale="sargam", degree=degree, octave=octave))
        good = self.filled(note("x1", [2, 1], "S"), note("x2", [4, 1], "P", -1), note("x3", [6, 1], "M"))
        self.assertEqual(realisation_errors(score("open"), good), [])
        cases = {
            "below the lowest": self.filled(note("x1", [2, 1], "M", -1)),        # 196 Hz, under A3
            "above the highest": self.filled(note("x1", [2, 1], "P")),           # 440.5 Hz, two cents over A4
            "lies outside": self.filled(note("x1", [1, 1], "S")),                # starts before the passage
            "must be a degree": self.filled(dict(id="x1", voice="sitar", kind="note", at=[2, 1], duration=[1, 1], pitch=dict(step="D", octave=4))),
            "only pitched notes": self.filled(dict(id="x1", voice="sitar", kind="unpitched", at=[2, 1], duration=[1, 1], unpitched=dict(sound="tabla-na"))),
        }
        for message, played in cases.items():
            with self.subTest(message):
                self.assertIn(message, " ".join(realisation_errors(score("open"), played)))
        # A passage that is still open may not be filled.
        self.assertIn("written inside the passage", " ".join(realisation_errors(score("open"), self.filled(note("x1", [8, 1], "S")))))

    def test_a_realisation_of_unpitched_sounds(self):
        hit = lambda i, at, sound: dict(id=i, voice="tabla", kind="unpitched", at=at, duration=[1, 1], unpitched=dict(sound=sound))
        played = self.filled(hit("t1", [8, 1], "tabla-dha"), hit("t2", [15, 1], "tabla-na"), keep=("alap-solo", "gat-solo"))
        self.assertEqual(realisation_errors(score("open"), played), [])
        played = self.filled(hit("t1", [8, 1], "snare-drum"), keep=("alap-solo", "gat-solo"))
        self.assertIn("only these sounds", " ".join(realisation_errors(score("open"), played)))

    def test_a_realisation_changes_nothing_else(self):
        note = dict(id="x1", voice="sitar", kind="note", at=[2, 1], duration=[2, 1], pitch=dict(scale="sargam", degree="S", octave=0))
        changes = {
            "a written event was changed": lambda d: d["events"][0].update(duration=[15, 1]),
            "timeline was changed": lambda d: d["timeline"]["tempo"][0].update(bpm=[72, 1]),
            "scales was changed": lambda d: d["scales"]["sargam"].update(description="Changed"),
            "omc.notation/0.1: changed": lambda d: d["extensions"]["omc.notation/0.1"]["dynamics"].append({"at": [2, 1], "mark": "ff", "voices": ["sitar"]}),
            "omc.tuning/0.2: changed": lambda d: d["extensions"]["omc.tuning/0.2"]["reference"].update(hz=[441, 1]),
            "must stand as it was written": lambda d: d["extensions"]["omc.open/0.1"]["passages"][0].update(instruction="Anything."),
        }
        for message, change in changes.items():
            with self.subTest(message):
                played = self.filled(note)
                change(played)
                self.assertIn(message, " ".join(realisation_errors(score("open"), played)))
        played = self.filled(note)
        played["extensions"]["omc.inflection/0.2"] = {"levels": {"x1": [{"at": [0, 1], "add": [0, 1]}, {"at": [2, 1], "add": [20, 1]}]}, "vibrato": {"x1": {"rate": [5, 1], "depth": [20, 1]}}}
        played["extensions"]["omc.notation/0.1"]["events"] = {"x1": {"articulations": ["accent"]}}
        self.assertEqual(realisation_errors(score("open"), played), [])
        played["extensions"]["omc.expression/0.1"] = {"glides": [{"from": "x1", "to": "s2"}]}
        self.assertIn("joins an invented note to a written one", " ".join(realisation_errors(score("open"), played)))

    def test_published_example(self):
        asked = load_document(ROOT / "examples/night-session.omc.json")
        played = load_document(ROOT / "examples/night-session-played.omc.json")
        self.assertEqual(realisation_errors(asked, played), [])
        self.assertEqual(missing(played), [])
        self.assertNotIn("open", plan(played))
        self.assertEqual(len(plan(asked)["open"]), 1)


class Plans(unittest.TestCase):
    def test_every_published_plan_has_the_published_shape(self):
        validator = Draft202012Validator(json.loads((PLANS / "plan.schema.json").read_text()))
        for path in PLANS.glob("*.plan.json"):
            self.assertEqual([e.message for e in validator.iter_errors(json.loads(path.read_text()))], [], path.name)
        for name in ("night-session", "night-session-played", "three-traditions"):
            self.assertEqual([e.message for e in validator.iter_errors(plan(load_document(ROOT / f"examples/{name}.omc.json")))], [], name)


class TextForm(unittest.TestCase):
    def test_conformance_texts(self):
        manifest = json.loads((CODE / "manifest.json").read_text())["files"]
        self.assertEqual({m["file"] for m in manifest}, {p.relative_to(CODE).as_posix() for p in CODE.glob("*/*.omc")})
        for item in manifest:
            text = (CODE / item["file"]).read_text()
            name = item["file"].split("/")[1][:-4]
            with self.subTest(item["file"]):
                if item["valid"]:
                    self.assertEqual(content_hash(compile_source(text, name)), item["content_hash"])
                else:
                    with self.assertRaises(CodeError) as caught:
                        compile_source(text, name)
                    line = re.match(r"line (\d+):", str(caught.exception))
                    self.assertEqual(int(line[1]) if line else None, item.get("line"))

    def test_valid_texts_survive_show_and_compile(self):
        for path in sorted((CODE / "valid").glob("*.omc")):
            with self.subTest(path.name):
                first = compile_source(path.read_text(), path.stem)
                text, lost = show(first)
                self.assertEqual(lost, [])
                again = compile_source(text, path.stem)
                self.assertEqual(content_hash(again), content_hash(first))
                def body(document):
                    # The order of dynamic marks standing at one position carries no meaning.
                    extensions = json.loads(json.dumps(document.get("extensions", {})))
                    marks = extensions.get("omc.notation/0.1", {}).get("dynamics")
                    if marks:
                        marks.sort(key=lambda m: json.dumps(m, sort_keys=True))
                    return json.dumps(extensions, sort_keys=True)
                self.assertEqual(body(again), body(first))

    def test_published_examples(self):
        for name in ("night-session", "three-traditions"):
            compiled = compile_source((ROOT / f"examples/{name}.omc").read_text(), name)
            self.assertEqual(json.loads(json.dumps(compiled)), json.loads((ROOT / f"examples/{name}.omc.json").read_text()))

    def test_every_keyword_of_the_grammar_is_read(self):
        grammar = re.search(r"```\nsource .*?```", (ROOT / "docs/code.md").read_text(), re.S)[0]
        words = set(re.findall(r'"([a-z]+)"', grammar)) - {"omc"}
        used = " ".join(p.read_text() for p in (CODE / "valid").glob("*.omc"))
        self.assertEqual({w for w in words if not re.search(rf"(^|[\s]){w}([\s(]|$)", used, re.M) and w not in ("r", "k", "s", "b", "bb", "vib", "bend", "level")}, set())


if __name__ == "__main__":
    unittest.main()
