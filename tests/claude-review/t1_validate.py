"""Test 1: meta-validate the 0.2 schema, validate the example, and try the README's own Layer 1 note."""
import json, sys, copy
from jsonschema import Draft202012Validator

REPO = sys.argv[1]
schema = json.load(open(f"{REPO}/schema/0.2/schema.json"))
example = json.load(open(f"{REPO}/examples/example-phrase.omc.json"))

Draft202012Validator.check_schema(schema)
print("schema is valid Draft 2020-12: OK")

v = Draft202012Validator(schema)
errs = list(v.iter_errors(example))
print(f"example-phrase.omc.json: {'VALID' if not errs else 'INVALID'}")
for e in errs:
    print("  ", list(e.path), e.message)

# README Layer 1 note, wrapped in a minimal 0.2 document
readme_note = {"pitch": "A4", "midi": 69, "frequency_hz": 440, "start_beat": 2.0,
               "duration_beats": 0.5, "velocity": 92, "instrument": "violin", "articulation": "legato"}
doc = copy.deepcopy(example)
doc["events"] = [dict(id="r1", **readme_note)]
errs = sorted(v.iter_errors(doc), key=lambda e: list(e.path))
print(f"README Layer-1 note as a 0.2 event: {'VALID' if not errs else 'INVALID'} ({len(errs)} errors)")
for e in errs:
    print("  ", list(e.path), e.message[:110])
