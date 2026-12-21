"""OMC 0.5: conformance files, canonical form, extensions, exchange, migration."""
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from omc_canonical import canonical_bytes, content_hash
from omc_exchange import PROVENANCE, diff, sign
from omc_migrate import migrate
from omc_validate import REGISTERED, ROOT, extension_errors, load_document, validate_document

FILES = ROOT / "conformance/0.5"
SCHEMA = json.loads((ROOT / "schema/0.5/schema.json").read_text())  # these files are judged as a 0.5 reader would


def example():
    return load_document(ROOT / "examples/example-phrase-0.5.omc.json")


class ConformanceFiles(unittest.TestCase):
    def test_every_file(self):
        manifest = json.loads((FILES / "manifest.json").read_text())["files"]
        listed = {m["file"] for m in manifest}
        self.assertEqual(listed, {p.relative_to(FILES).as_posix() for p in FILES.glob("*/*.json")})
        for item in manifest:
            with self.subTest(item["file"]):
                try:
                    document = load_document(FILES / item["file"])
                    errors = validate_document(document, SCHEMA)
                except ValueError as error:
                    errors = [str(error)]
                self.assertEqual(not errors, item["valid"], errors)
                if item["valid"]:
                    self.assertEqual(content_hash(document), item["content_hash"])

    def test_each_invalid_file_breaks_one_rule(self):
        for path in (FILES / "invalid").glob("*.json"):
            try:
                errors = validate_document(load_document(path))
            except ValueError:
                continue
            with self.subTest(path.name):
                self.assertLessEqual(len({e.split(":")[0] for e in errors}), 1, errors)

    def test_published_schemas_never_change(self):
        published = {"0.2": "b60b4cc7bde473de19d984396f21fdff537143b25465c61917a556331de75685", "0.3": "afc17c7107fdde61fa71559d4abb2c014a200bb1ffd69d672c49c4f58679941b", "0.4": "89de9c52a2afe6557bcb6af55acbcc73e911f0ddee28f319d2e00352ef9fa50d",
                     "0.5": "5e5b8b9450905471d2ace15a9297a8e240703568782ce0cecdaec45a2828e9d1"}
        for version, digest in published.items():
            data = (ROOT / f"schema/{version}/schema.json").read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, version)


class Canonical(unittest.TestCase):
    def test_same_music_same_hash(self):
        a = example()
        b = {k: a[k] for k in reversed(list(a))}
        b["events"] = [dict(reversed(list(e.items()))) for e in reversed(a["events"])]
        b["events"][0]["pitch"] = dict(b["events"][0]["pitch"], alter=[0, 1])
        b["events"][1]["kind"] = "note"
        b["extensions"] = {"org.example.other/1.0": {"x": 0.1}}
        b["timeline"] = dict(a["timeline"])
        self.assertEqual(canonical_bytes(a), canonical_bytes(b))
        b["events"][0]["at"] = [5, 1]
        self.assertNotEqual(content_hash(a), content_hash(b))

    def test_independent_recipe(self):
        # The section 8 recipe, written again without the reference code.
        d = json.loads((ROOT / "examples/example-phrase-0.5.omc.json").read_text())
        d.pop("extensions")
        d["events"] = sorted((dict(e, kind="note") for e in d["events"]), key=lambda e: e["at"][0] / e["at"][1])
        text = json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        self.assertEqual("sha256:" + hashlib.sha256(text.encode()).hexdigest(), content_hash(example()))

    def test_names_sort_by_utf16(self):
        d = example()
        d["events"] = [dict(d["events"][0], id=i) for i in ("\uff61", "\U0001f3b5")]
        d["extensions"] = {}
        self.assertEqual([e["id"] for e in json.loads(canonical_bytes(d))["events"]], ["\U0001f3b5", "\uff61"])


class Extensions(unittest.TestCase):
    def errors(self, name, body):
        d = example()
        d["events"].append(dict(id="r", voice="v1", kind="rest", at=[4, 1], duration=[1, 1]))
        d["extensions"] = {name: body}
        self.assertEqual(validate_document(d), [])
        return extension_errors(d)

    def test_registry_matches_files(self):
        found = {p.parent.relative_to(ROOT / "extensions").as_posix() for p in (ROOT / "extensions").rglob("schema.json")}
        self.assertEqual(found, set(REGISTERED))
        text = (ROOT / "extensions/README.md").read_text()
        for name in REGISTERED:
            self.assertIn(f"`{name}`", text)

    def test_valid_and_invalid_bodies(self):
        pitch = dict(step="D", octave=5)
        good = [("omc.analysis/0.2", {"readings": [{"by": "A", "events": {"e1": {"chord": "Am"}, "r": {"phrase_role": "breath"}}}, {"by": "B"}]}),
                ("omc.grace/0.1", {"groups": [{"before": "e1", "voice": "v1", "at": [0, 1], "notes": [{"pitches": [pitch]}]}]}),
                ("omc.midi/0.1", {"events": {"e1": {"velocity": 1}}}),
                ("omc.notation/0.1", {"events": {"e1": {"lyrics": [{"text": "آ"}]}}, "slurs": [{"from": "e1", "to": "e3"}],
                                      "dynamics": [{"at": [0, 1], "mark": "mf", "voices": ["v1"]}]})]
        bad = [("omc.analysis/0.2", {"readings": [{"by": "A", "events": {"nope": {}}}]}),
               ("omc.analysis/0.2", {"readings": [{}]}),
               ("omc.grace/0.1", {"groups": [{"before": "r", "notes": [{"pitches": [pitch]}]}]}),
               ("omc.grace/0.1", {"groups": [{"before": "e1", "notes": [{"pitches": [pitch]}]}] * 2}),
               ("omc.grace/0.1", {"groups": [{"notes": [{"pitches": [dict(pitch, alter=[2, 2])]}]}]}),
               ("omc.midi/0.1", {"events": {"e1": {"velocity": 128}}}),
               ("omc.notation/0.1", {"slurs": [{"from": "e3", "to": "e1"}]}),
               ("omc.notation/0.1", {"dynamics": [{"at": [0, 2], "mark": "mf"}]}),
               ("omc.notation/0.1", {"dynamics": [{"at": [0, 1], "mark": "loud"}]}),
               ("omc.notation/0.1", {"dynamics": [{"at": [0, 1], "mark": "p", "voices": ["zz"]}]})]
        for name, body in good:
            with self.subTest(body=body):
                self.assertEqual(self.errors(name, body), [])
        for name, body in bad:
            with self.subTest(body=body):
                self.assertTrue(self.errors(name, body))

    def test_cli_separates_core_from_extension_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "x.json"
            path.write_text(json.dumps(dict(example(), extensions={"omc.midi/0.1": {}})))
            run = subprocess.run([sys.executable, str(ROOT / "omc_validate.py"), str(path)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn("VALID (OMC 0.5), but with extension errors", run.stdout)


class Exchange(unittest.TestCase):
    def test_two_agents(self):
        first = example()
        self.assertEqual(extension_errors(first), [])
        # An agent adds a reading: the music, and so the last hash, is unchanged.
        read = copy.deepcopy(first)
        read["extensions"]["omc.analysis/0.2"]["readings"].append({"by": "Second agent", "note": "Also heard in C"})
        self.assertEqual(extension_errors(read), [])
        self.assertEqual(diff(first, read), [])
        # An agent edits a note. Unrecorded, the change shows; recorded, it is linked.
        edited = copy.deepcopy(read)
        edited["events"][1]["pitch"]["step"] = "F"
        self.assertIn("does not match", extension_errors(edited)[0])
        signed = sign(edited, "Second agent", "edited", note="G to F")
        self.assertEqual(extension_errors(signed), [])
        steps = signed["extensions"][PROVENANCE]["steps"]
        self.assertEqual(steps[-1]["from"], [content_hash(first)])
        self.assertEqual(len(diff(first, signed)), 1)
        self.assertTrue(diff(first, signed)[0].startswith("changed e2: pitch"))

    def test_diff_added_and_removed(self):
        a, b = example(), example()
        b["events"][2]["id"] = "e9"
        self.assertEqual([line.split(":")[0] for line in diff(a, b)], ["removed e3", "added e9"])


class Documentation(unittest.TestCase):
    def test_guide_example_is_valid(self):
        text = (ROOT / "docs/for-agents.md").read_text()
        document = json.loads(re.search(r"```json\n(\{\n  \"spec\".*?)```", text, re.S)[1])
        self.assertEqual(validate_document(document), [])
        readings = json.loads("{" + re.search(r"```json\n(\"extensions\".*?)```", text, re.S)[1] + "}")
        self.assertEqual(extension_errors(dict(document, **readings)), [])
        blocks = re.findall(r"```json\n(\"extensions\".*?)```", text, re.S)
        self.assertEqual(len(blocks), 2)
        for block in blocks:
            self.assertEqual(extension_errors(dict(document, **json.loads("{" + block + "}"))), [])

    def test_local_links_exist(self):
        for path in [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md"), *ROOT.glob("*/README.md"), ROOT / "schema/0.5/README.md", ROOT / "schema/0.6/README.md", ROOT / "llms.txt"]:
            for link in re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", path.read_text()):
                with self.subTest(file=path.name, link=link):
                    self.assertTrue((path.parent / link).exists())


class Migration(unittest.TestCase):
    def test_old_examples(self):
        for version in ("0.3", "0.4"):
            new = migrate(load_document(ROOT / f"examples/example-phrase-{version}.omc.json"))
            self.assertEqual(validate_document(new), [])
        bad = load_document(ROOT / "examples/example-phrase-0.4.omc.json")
        bad["events"][0]["pitch"]["alter"] = [5, 1]
        with self.assertRaisesRegex(ValueError, "three|3 semitones"):
            migrate(bad)
        with self.assertRaises(ValueError):
            migrate(migrate(example()))  # already current


if __name__ == "__main__":
    unittest.main()
