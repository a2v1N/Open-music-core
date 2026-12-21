"""OMC 0.6: scales and degrees, free and simultaneous meters, tuning, inflection, strokes, and the source language."""
import copy
import json
import math
from pathlib import Path
import unittest

from omc_canonical import content_hash
from omc_code import CodeError, compile_source, show
from omc_interop.common import ConversionError
from omc_interop.midi import export_midi
from omc_interop.musicxml import export_musicxml, import_musicxml
from omc_migrate import migrate
from omc_parts import make_parts
from omc_perform import missing, plan
from omc_validate import ROOT, extension_errors, load_document, validate_document

FILES = ROOT / "conformance/0.6"
PLANS = ROOT / "conformance/production"


def production(name):
    return load_document(PLANS / f"{name}.omc.json")


def sounds(document):
    return {n["event"]: n for n in plan(document)["notes"]}


class ConformanceFiles(unittest.TestCase):
    def test_every_file(self):
        manifest = json.loads((FILES / "manifest.json").read_text())["files"]
        self.assertEqual({m["file"] for m in manifest}, {p.relative_to(FILES).as_posix() for p in FILES.glob("*/*.json")})
        for item in manifest:
            with self.subTest(item["file"]):
                try:
                    document = load_document(FILES / item["file"])
                    errors = validate_document(document)
                except ValueError as error:
                    errors = [str(error)]
                self.assertEqual(not errors, item["valid"], errors)
                if item["valid"]:
                    self.assertEqual(content_hash(document), item["content_hash"])
                else:
                    self.assertLessEqual(len({e.split(":")[0] for e in errors}), 1, errors)

    def test_every_05_file_keeps_its_verdict(self):
        old = {m["file"]: m["valid"] for m in json.loads((ROOT / "conformance/0.5/manifest.json").read_text())["files"]}
        new = {m["file"]: m["valid"] for m in json.loads((FILES / "manifest.json").read_text())["files"]}
        self.assertEqual({k: new[k] for k in old}, old)


class Core(unittest.TestCase):
    def test_order_of_markers_and_voices_does_not_change_the_hash(self):
        a = load_document(FILES / "valid/meters-per-voice.omc.json")
        a["timeline"]["meter"].append(dict(at=[6, 1], numerator=5, denominator=8, voices=["b", "a"]))
        b = copy.deepcopy(a)
        b["timeline"]["meter"][-1]["voices"].reverse()
        b["timeline"]["meter"][-2:] = reversed(b["timeline"]["meter"][-2:])
        self.assertEqual(validate_document(a), [])
        self.assertEqual(validate_document(b), [])
        self.assertEqual(content_hash(a), content_hash(b))

    def test_order_of_degrees_is_a_fact(self):
        a = load_document(FILES / "valid/degree-pitch.omc.json")
        b = copy.deepcopy(a)
        b["scales"]["slendro"]["degrees"].reverse()
        self.assertNotEqual(content_hash(a), content_hash(b))

    def test_05_documents_do_not_gain_the_new_members(self):
        old = load_document(ROOT / "conformance/0.5/valid/minimal.omc.json")
        for change in (dict(scales={"s": {"degrees": ["a"]}}), dict(timeline=dict(old["timeline"], meter=[dict(at=[0, 1], free=True)]))):
            self.assertNotEqual(validate_document(dict(old, **change)), [])

    def test_migration_from_05(self):
        source = load_document(ROOT / "examples/example-phrase-0.5.omc.json")
        new = migrate(source)
        self.assertEqual(new["spec"], "open-music-core/0.6")
        self.assertEqual(validate_document(new) + extension_errors(new), [])
        steps = new["extensions"]["omc.provenance/0.1"]["steps"]
        self.assertEqual(steps[-1]["from"], [content_hash(source)])
        self.assertEqual(steps[-1]["result"], content_hash(new))


class Extensions(unittest.TestCase):
    def broken(self, name, extension, change):
        document = production(name)
        change(document["extensions"][extension])
        self.assertEqual(validate_document(document), [])
        return " ".join(extension_errors(document))

    def test_tuning_rules(self):
        t = "omc.tuning/0.2"
        self.assertIn("exactly the degrees", self.broken("scales", t, lambda b: b["scales"]["just"]["degrees"].pop("mi")))
        self.assertIn("rise", self.broken("scales", t, lambda b: b["scales"]["just"]["degrees"].update(mi=[702, 1])))
        self.assertIn("below the period", self.broken("scales", t, lambda b: b["scales"]["just"]["degrees"].update(sol=[1200, 1])))
        self.assertIn("declares no such scale", self.broken("scales", t, lambda b: b["scales"].update(pelog=b["scales"]["just"])))
        self.assertIn("reduced", self.broken("scales", t, lambda b: b.update(octave=[2406, 2])))

    def test_inflection_rules(self):
        i = "omc.inflection/0.1"
        self.assertIn("forward in time", self.broken("inflection", i, lambda b: b["curves"]["bend"].reverse()))
        self.assertIn("past the end", self.broken("inflection", i, lambda b: b["curves"]["both"].append(dict(at=[5, 2], cents=[0, 1]))))
        self.assertIn("no such pitched event", self.broken("inflection", i, lambda b: b["vibrato"].update(nobody=b["vibrato"]["shake"])))
        self.assertIn("inside its event", self.broken("inflection", i, lambda b: b["vibrato"]["shake"].update({"from": [4, 1]})))
        document = production("inflection")
        document["extensions"]["omc.expression/0.1"] = dict(glides=[{"from": "bend", "to": "shake"}])
        self.assertIn("already has a glide", " ".join(extension_errors(document)))

    def test_stroke_rules(self):
        s = "omc.strokes/0.1"
        self.assertIn("already defined", self.broken("strokes", s, lambda b: b["sounds"].update({"tabla-na": b["sounds"]["gong-ageng"]})))
        self.assertIn("no such sound", self.broken("strokes", s, lambda b: b["sounds"]["gong-ageng"].update(of=["tabla-na", "nothing"])))
        document = production("strokes")
        del document["extensions"][s]
        self.assertTrue(any("gong-ageng" in gap for gap in missing(document)))

    def test_shared_strokes_are_well_formed(self):
        shared = load_document(ROOT / "extensions/omc.strokes/0.1/vocabulary.json")["sounds"]
        listed = load_document(ROOT / "extensions/omc.instruments/0.1/instruments.json")["sounds"]
        document = production("strokes")
        document["extensions"]["omc.strokes/0.1"] = dict(sounds={"x-" + k: v for k, v in shared.items()})
        errors = [e for e in extension_errors(document) if "/of" not in e]
        self.assertEqual(errors, [])
        for entry in shared.values():
            for part in entry.get("of", []):
                self.assertTrue(part in shared or part in listed)


class Performance(unittest.TestCase):
    # Worked out by hand from PRODUCTION.md, not taken from the program.
    def test_letters_with_a_stretched_octave(self):
        notes = sounds(production("scales"))
        self.assertAlmostEqual(notes["j0"]["hz"], 440 * 2 ** (-900 / 1200), 4)
        self.assertAlmostEqual(notes["c"]["hz"], 440 * 2 ** ((1203 - 900) / 1200), 4)

    def test_degrees(self):
        notes = sounds(production("scales"))
        self.assertEqual(notes["s0"]["hz"], 268)
        self.assertAlmostEqual(notes["s1"]["hz"], 268 * 2 ** (474 / 1200), 4)
        self.assertAlmostEqual(notes["s2"]["hz"], 268 * 2 ** (1210 / 1200), 4)
        self.assertAlmostEqual(notes["s3"]["hz"], 268 * 2 ** ((955 - 1210) / 1200), 4)
        c4 = 440 * 2 ** (-900 / 1200)
        self.assertAlmostEqual(notes["j1"]["hz"], c4 * 2 ** (702 / 1200), 4)
        self.assertAlmostEqual(notes["j2"]["hz"], c4 * 2 ** ((1200 + 386) / 1200), 4)

    def test_untuned_scale_is_never_guessed(self):
        document = production("scales")
        del document["extensions"]["omc.tuning/0.2"]["scales"]["slendro"]
        with self.assertRaisesRegex(ValueError, "no tuning"):
            plan(document)

    def test_old_tuning_is_still_read(self):
        document = production("tuning")
        self.assertIn("omc.tuning/0.1", document["extensions"])
        self.assertEqual(plan(document)["assumed"], [])

    def test_curve_and_vibrato(self):
        notes = sounds(production("inflection"))
        # Seconds count from the start of each sound.
        self.assertEqual(notes["bend"]["curve"], [[0.5, 0], [1, 200], [1.5, -50]])
        self.assertEqual((notes["shake"]["start"], notes["shake"]["vibrato"]), (2, {"from": 0.5, "rate": 5, "depth": 30}))
        self.assertEqual((notes["both"]["start"], notes["both"]["curve"]), (4, [[0, -100], [0.25, 0]]))
        self.assertEqual(notes["both"]["vibrato"], {"from": 0, "rate": 5.5, "depth": 12.5})
        self.assertNotIn("curve", notes["shake"])

    def test_published_plans_have_the_published_shape(self):
        from jsonschema import Draft202012Validator
        validator = Draft202012Validator(json.loads((PLANS / "plan.schema.json").read_text()))
        for path in [*PLANS.glob("*.plan.json")]:
            self.assertEqual([e.message for e in validator.iter_errors(json.loads(path.read_text()))], [], path.name)
        self.assertEqual(list(validator.iter_errors(plan(load_document(ROOT / "examples/shur-for-ensemble.omc.json")))), [])

    def test_accent_belongs_to_the_start_only(self):
        notes = sounds(production("swell-and-accents"))
        self.assertEqual(notes["e1"]["level"], [(49 + 96) / 2 + 10, 96])

    def test_meter_does_not_move_any_sound(self):
        document = production("strokes")
        before = plan(document)["notes"]
        document["timeline"]["meter"] = [dict(at=[0, 1], free=True)]
        self.assertEqual(plan(document)["notes"], before)


SOURCE = (ROOT / "examples/three-traditions.omc").read_text()


class Language(unittest.TestCase):
    def test_examples_compile_to_the_published_documents(self):
        for name in ("three-traditions",):
            compiled = compile_source((ROOT / f"examples/{name}.omc").read_text(), name)
            self.assertEqual(json.loads(json.dumps(compiled)), json.loads((ROOT / f"examples/{name}.omc.json").read_text()))
            self.assertEqual(missing(compiled), [])
        self.assertEqual(missing(compile_source((ROOT / "examples/one-melody.omc").read_text())), [])

    def test_show_and_compile_keep_the_music(self):
        for path in (ROOT / "examples/three-traditions.omc.json", ROOT / "examples/shur-for-ensemble.omc.json", *PLANS.glob("*.omc.json")):
            document = load_document(path)
            if document["spec"] != "open-music-core/0.6":
                document = migrate(document)
            with self.subTest(path.name):
                if path.name == "scales.omc.json":
                    # One of its voices mixes a scale with letters, which the language does not write.
                    self.assertRaisesRegex(ValueError, "mixes", show, document)
                    continue
                text, lost = show(document)
                again = compile_source(text, document["id"])
                key = lambda d: sorted((e["voice"], str(e["at"]), str(e["duration"]), json.dumps(e.get("pitch") or e.get("unpitched") or "rest", sort_keys=True)) for e in d["events"])
                self.assertEqual(key(again), key(document))
                self.assertEqual(again["timeline"], json.loads(json.dumps(document["timeline"], default=int)))
                self.assertEqual(again.get("scales"), document.get("scales"))
                if not lost:
                    a, b = plan(document)["notes"], plan(again)["notes"]
                    strip = lambda notes: sorted((n["start"], n["end"], str(n.get("hz")), str(n.get("sound")), str(n["level"]), str(n.get("curve")), str(n.get("vibrato"))) for n in notes)
                    self.assertEqual(strip(a), strip(b))

    def test_every_piece_in_the_guide_compiles(self):
        import re
        pieces = re.findall(r"```\n(omc 0\.6\n.*?)```", (ROOT / "docs/code.md").read_text(), re.S)
        self.assertEqual(len(pieces), 2)
        for piece in pieces:
            document = compile_source(piece)
            self.assertEqual([g for g in missing(document) if "reference" not in g], [])

    def test_guide_for_agents_block_is_valid(self):
        import re
        block = re.search(r"```json\n(\"scales\".*?)```", (ROOT / "docs/for-agents.md").read_text(), re.S)[1]
        document = dict(spec="open-music-core/0.6", id="x", voices=[dict(id="drum")], events=[], **json.loads("{" + block + "}"))
        self.assertEqual(validate_document(document), [])

    def test_mistakes_name_their_line(self):
        cases = {
            "voice v = violin\nv:\n  'ji:1": "names no scale",
            "scale s = a b\nvoice v = violin scale s\nv:\n  'c:1": "no degree 'c'",
            "scale s from 440 = a:0 b\n": "cents of every degree",
            "scale s = a a\n": "repeated degree",
            "meter 7/8 3+3+2\n": "add up",
            "voice v = violin\nv:\n  C4:1 | D4:1": "does not add up",
            "voice v = violin\nv:\n  r:1 vib(5,20)": "must follow a pitched note",
            "voice v = violin\nv:\n  C4:1 bend(0:0, 1:5)": "cannot read",
            "voice d = percussion\nd:\n  *tabla-xyz:1": "unknown sound",
            "sound tabla-na = \"tabla\" \"again\"\nvoice d = percussion\nd:\n  *tabla-na:1": "already defined",
        }
        for body, message in cases.items():
            with self.subTest(message):
                with self.assertRaisesRegex(CodeError, message):
                    compile_source("omc 0.6\ntempo 60\n" + body)

    def test_free_meter_takes_no_bar_check(self):
        document = compile_source("omc 0.6\nmeter free\ntempo 60\nvoice v = violin\nv:\n  !mf C4:7/3 | D4:1/5 |")
        self.assertEqual(document["timeline"]["meter"], [dict(at=[0, 1], free=True)])

    def test_each_voice_is_checked_against_its_own_meter(self):
        head = "omc 0.6\nmeter 4/4\nmeter 3/4 for b\ntempo 60\nvoice a = violin\nvoice b = viola\n"
        compile_source(head + "a:\n  C4:4 |\nb:\n  C4:3 | C4:1")
        with self.assertRaisesRegex(CodeError, "b: the bar does not add up"):
            compile_source(head + "a:\n  C4:4 |\nb:\n  C4:4 |")


class Converters(unittest.TestCase):
    def test_staff_formats_report_what_they_cannot_carry(self):
        document = load_document(ROOT / "examples/three-traditions.omc.json")
        data, report = export_musicxml(document)
        codes = {n["code"] for n in report.as_dict()["notices"]}
        self.assertLessEqual({"degree-names", "degree-rounded", "free-meter", "meter-per-voice", "meter-groups"}, codes)
        back, _ = import_musicxml(data)
        self.assertEqual(len([e for e in back["events"] if e.get("kind") != "rest"]), len(document["events"]))
        with self.assertRaisesRegex(ConversionError, "no pitch rounding"):
            export_midi(document)

    def test_written_degrees_sound_where_the_tuning_puts_them(self):
        document = production("scales")
        document["extensions"]["omc.tuning/0.2"].pop("octave")
        data, _ = export_musicxml(document)
        back, _ = import_musicxml(data)
        heights = sorted(12 * e["pitch"]["octave"] + dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)[e["pitch"]["step"]] + e["pitch"].get("alter", [0, 1])[0] / e["pitch"].get("alter", [0, 1])[1]
                         for e in back["events"] if "pitch" in e)
        wanted = sorted(12 * 4 + 9 + 12 * math.log2(n["hz"] / 440) for n in plan(document)["notes"])
        for a, b in zip(heights, wanted):
            self.assertAlmostEqual(a, b, 3)

    def test_untuned_degrees_are_refused(self):
        document = load_document(FILES / "valid/degree-pitch.omc.json")
        with self.assertRaisesRegex(ConversionError, "needs a tuning"):
            export_musicxml(document)

    def test_parts(self):
        parts = make_parts(load_document(ROOT / "examples/three-traditions.omc.json"))
        self.assertEqual([p[0] for p in parts], ["saron", "sitar", "drum", "gong"])
        drum = parts[2][1].decode()
        self.assertIn("<beats>7</beats><beat-type>4</beat-type>", drum.replace("\n", "").replace(" ", ""))
        parts = make_parts(compile_source((ROOT / "examples/one-melody.omc").read_text()))
        self.assertEqual(len(parts), 4)


if __name__ == "__main__":
    unittest.main()
