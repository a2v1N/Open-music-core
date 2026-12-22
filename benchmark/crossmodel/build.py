"""Build the page given to each model, and the expected answers, from the repository itself."""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from omc_code import compile_source
from omc_perform import plan
HERE = ROOT / "benchmark/crossmodel"


def tidy(document):
    return re.sub(r"\[\s+(-?\d+),\s+(\d+)\s+\]", r"[\1, \2]", json.dumps(document, ensure_ascii=False, indent=1))


def build():
    out = [(HERE / "task.md").read_text()]
    out.append("# Scores\n")
    expected = {}
    for name in ("piece-1", "piece-2", "piece-3", "written"):
        document = compile_source((HERE / f"pieces/{name}.omc").read_text(), name)
        performance = plan(document)
        assert performance["assumed"] == [], performance["assumed"]
        expected[name] = dict(document=json.loads(json.dumps(document)), plan=performance["notes"], open=performance.get("open", []))
        if name != "written":
            out.append(f"## {name}\n\n```json\n{tidy(document)}\n```\n")
    out.append("# The standard\n\nThe three texts below are given whole and unchanged. Links in them lead to files you do not have; you do not need them, except the two lists given after the texts.\n")
    for path in ("SPEC.md", "PRODUCTION.md", "extensions/README.md"):
        out.append(f"---\n\n<!-- {path} -->\n\n" + (ROOT / path).read_text())
    strokes = json.loads((ROOT / "extensions/omc.strokes/0.1/vocabulary.json").read_text())["sounds"]
    out.append("---\n\n## Lists\n\nShared strokes (`extensions/omc.strokes/0.1/vocabulary.json`): " + ", ".join(f"`{s}`" for s in strokes) +
               ".\n\nInstruments used here (`extensions/omc.instruments/0.1/instruments.json`): `trumpet`, `double-bass`, `cello`, `alto-saxophone`; any other is `other` with a `description`. Unpitched sounds used here (same file): `ride-cymbal`, `snare-drum`.\n\n"
               "Shapes of the extensions used here, by example:\n\n```json\n" + tidy({
                   "omc.instruments/0.1": {"voices": {"v": {"instrument": "flute"}, "w": {"instrument": "other", "description": "a description"}}},
                   "omc.tuning/0.2": {"reference": {"step": "A", "octave": 4, "hz": [440, 1]}, "octave": [1200, 1],
                                      "offsets": [{"step": "E", "alter": [-1, 2], "cents": [-15, 1]}],
                                      "scales": {"name": {"tonic": {"hz": [300, 1]}, "period": [1200, 1], "degrees": {"a": [0, 1], "b": [240, 1]}}}},
                   "omc.notation/0.1": {"dynamics": [{"at": [0, 1], "mark": "mf", "voices": ["v"]}], "events": {"e1": {"articulations": ["staccato"], "fermata": True}}},
                   "omc.expression/0.1": {"swells": [{"from": [0, 1], "to": [3, 1], "mark": "f", "voices": ["v"]}], "glides": [{"from": "e1", "to": "e2"}]},
                   "omc.inflection/0.2": {"curves": {"e1": [{"at": [0, 1], "cents": [0, 1]}, {"at": [1, 1], "cents": [-50, 1]}]},
                                          "vibrato": {"e1": {"rate": [5, 1], "depth": [20, 1], "from": [0, 1]}},
                                          "levels": {"e1": [{"at": [0, 1], "add": [0, 1]}, {"at": [1, 1], "add": [20, 1]}]}},
                   "omc.feel/0.1": {"swing": [{"from": [0, 1], "to": [8, 1], "unit": [1, 2], "ratio": [2, 1], "voices": ["v"]}]},
                   "omc.form/0.1": {"spans": [{"id": "a", "kind": "section", "from": [0, 1], "to": [8, 1], "name": "Theme"},
                                              {"id": "b", "kind": "section", "from": [8, 1], "to": [16, 1], "returns": "a", "varied": True}]},
                   "omc.open/0.1": {"passages": [{"id": "solo", "from": [8, 1], "to": [16, 1], "voices": ["v"], "instruction": "What to play.", "scale": "name",
                                                  "lowest": {"step": "C", "octave": 4}, "highest": {"step": "C", "octave": 5}},
                                                 {"id": "fill", "from": [8, 1], "to": [16, 1], "voices": ["w"], "instruction": "What to play.", "sounds": ["snare-drum"]}]}}) +
               "\n```\n\n`omc.expression/0.1` also holds `tempo_ramps`, `techniques` and `pedal`, and `omc.grace/0.1` holds grace notes. None of them is used here.\n")
    return "\n".join(out), expected


if __name__ == "__main__":
    page, expected = build()
    (HERE / "page-for-models.md").write_text(page)
    (HERE / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1) + "\n")
    print(len(page.split()), "words;", {k: len(v["plan"]) for k, v in expected.items()}, "sounds")
