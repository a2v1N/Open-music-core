"""Test 4: run the same A/B cases against the 0.3 proposal: schema + a small conformance checker
for the rules JSON Schema cannot express (reduced fractions, unique ids, declared voices, extension refs)."""
import json, sys, copy, math
from fractions import Fraction as F
from jsonschema import Draft202012Validator

P = sys.argv[1]
schema = json.load(open(f"{P}/schema-0.3-proposal.json"))
base = json.load(open(f"{P}/example-phrase.omc.json"))
Draft202012Validator.check_schema(schema)
V = Draft202012Validator(schema)

def fractions(doc):
    tl = doc.get("timeline", {})
    for sec in ("meter", "tempo", "key_signature"):
        for x in tl.get(sec, []):
            yield x["at"]
            if sec == "tempo": yield x["bpm"]; yield x["beat"]
    for e in doc.get("events", []):
        yield e["at"]; yield e["duration"]
        if "pitch" in e and "alter" in e["pitch"]: yield e["pitch"]["alter"]

def conformance(doc):
    errs = []
    for fr in fractions(doc):
        if isinstance(fr, list) and len(fr) == 2 and all(isinstance(v, int) for v in fr) and fr[1] >= 1 and math.gcd(*fr) != 1:
            errs.append(f"fraction {fr} not reduced")
    ids = [e["id"] for e in doc["events"]]
    if len(ids) != len(set(ids)): errs.append("duplicate event id")
    voices = {v["id"] for v in doc.get("voices", [])}
    for e in doc["events"]:
        if "voice" in e and e["voice"] not in voices: errs.append(f"undeclared voice {e['voice']}")
        if len(voices) > 1 and "voice" not in e: errs.append(f"{e['id']} needs a voice")
        alt = e.get("pitch", {}).get("alter")
        if alt and abs(F(*alt)) > 3: errs.append("alter out of range")
    for sec in ("meter", "tempo"):
        lst = doc["timeline"][sec]
        if F(*lst[0]["at"]) != 0: errs.append(f"{sec} must start at 0")
    for ns, ext in doc.get("extensions", {}).items():
        for eid in ext.get("events", {}):
            if eid not in ids: errs.append(f"{ns} references missing event {eid}")
    return errs

def check(doc):
    s = [e.message for e in V.iter_errors(doc)]
    c = conformance(doc) if not s else []
    return (not s and not c), (s or c)

ok, why = check(base)
print(f"0.3 example: {'VALID' if ok else 'INVALID ' + str(why)}")

def mut(fn):
    d = copy.deepcopy(base); fn(d); return d
def ev(i, k, v): return lambda d: d["events"][i].__setitem__(k, v)

A = [
    ("division by zero: at = [1,0]",              ev(0, "at", [1, 0])),
    ("negative duration [-1,1]",                  ev(0, "duration", [-1, 1])),
    ("negative start time [-4,1]",                ev(0, "at", [-4, 1])),
    ("negative denominator [1,-2]",               ev(1, "at", [1, -2])),
    ("zero-length note [0,1]",                    ev(0, "duration", [0, 1])),
    ("non-reduced [2,2]",                         ev(1, "at", [2, 2])),
    ("duplicate event ids",                       ev(1, "id", "e1")),
    ("undeclared voice v9",                       ev(0, "voice", "v9")),
    ("octave 9999",                               lambda d: d["events"][0]["pitch"].__setitem__("octave", 9999)),
    ("both pitch and unpitched",                  ev(0, "unpitched", {"sound": "kick"})),
    ("extension refers to missing e99",           lambda d: d["extensions"]["omc.analysis/0.1"]["events"].__setitem__("e99", {})),
    ("un-namespaced extension key 'interpretation'", lambda d: d["extensions"].__setitem__("interpretation", {})),
    ("tempo map not starting at 0",               lambda d: d["timeline"]["tempo"][0].__setitem__("at", [4, 1])),
]
print("A. should be INVALID:")
for n, f in A:
    ok, _ = check(mut(f)); print(f"  {'ACCEPTED (gap)' if ok else 'rejected'}  {n}")

B = [
    ("koron: E with alter [-1,2]",                lambda d: d["events"][0]["pitch"].__setitem__("alter", [-1, 2])),
    ("unpitched percussion",                      lambda d: (d["events"][0].pop("pitch"), d["events"][0].__setitem__("unpitched", {"sound": "gm:36"}))),
    ("6/8, 60 per dotted quarter",                lambda d: (d["timeline"].__setitem__("meter", [{"at": [0,1], "numerator": 6, "denominator": 8}]),
                                                            d["timeline"].__setitem__("tempo", [{"at": [0,1], "bpm": [60,1], "beat": [3,2]}]))),
    ("tempo change at bar 2",                     lambda d: d["timeline"]["tempo"].append({"at": [4,1], "bpm": [120,1], "beat": [1,1]})),
    ("meter change 4/4 -> 7/8",                   lambda d: d["timeline"]["meter"].append({"at": [4,1], "numerator": 7, "denominator": 8})),
    ("septuplet [1,7]",                           ev(0, "duration", [1, 7])),
    ("velocity via omc.performance extension",    lambda d: d["extensions"].__setitem__("omc.performance/0.1", {"events": {"e1": {"velocity": 92}}})),
]
print("B. should be VALID:")
for n, f in B:
    ok, why = check(mut(f)); print(f"  {'accepted' if ok else 'REJECTED (gap) ' + str(why[:1])}  {n}")

# Deterministic seconds under the proposal: piecewise tempo map
def seconds(doc, q):
    q = F(q); tempo = sorted(doc["timeline"]["tempo"], key=lambda t: F(*t["at"]))
    s = F(0)
    for i, t in enumerate(tempo):
        start = F(*t["at"]); end = F(*tempo[i+1]["at"]) if i + 1 < len(tempo) else None
        if q <= start: break
        seg_end = q if end is None or q < end else end
        s += (seg_end - start) / F(*t["beat"]) * 60 / F(*t["bpm"])
    return s
d = mut(B[3][1])
print("Seconds, tempo 90 then 120 at quarter 4:", [str(seconds(d, x)) for x in (0, 2, 4, 6)])
d = mut(B[2][1])
print("Seconds, 6/8 at 60 per dotted quarter, quarter 3:", str(seconds(d, 3)))
