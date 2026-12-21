"""Test 2: documents a deterministic core should reject (but the 0.2 schema accepts),
things a music core must express (but the 0.2 schema rejects), and ambiguity probes."""
import json, sys, copy
from fractions import Fraction as F
from jsonschema import Draft202012Validator

REPO = sys.argv[1]
schema = json.load(open(f"{REPO}/schema/0.2/schema.json"))
base = json.load(open(f"{REPO}/examples/example-phrase.omc.json"))
V = Draft202012Validator(schema)

def valid(doc):
    return not any(True for _ in V.iter_errors(doc))

def mut(fn):
    d = copy.deepcopy(base); fn(d); return d

def setp(path, val):
    def f(d):
        o = d
        for k in path[:-1]:
            o = o[k]
        o[path[-1]] = val
    return f

print("== A. Meaningless or contradictory documents: should be INVALID ==")
cases_A = [
    ("division by zero: at = [1,0]",                setp(["events", 0, "at"], [1, 0])),
    ("negative duration [-1,1]",                    setp(["events", 0, "duration"], [-1, 1])),
    ("negative start time at = [-4,1]",             setp(["events", 0, "at"], [-4, 1])),
    ("negative denominator at = [1,-2]",            setp(["events", 1, "at"], [1, -2])),
    ("zero-length note duration = [0,1]",           setp(["events", 0, "duration"], [0, 1])),
    ("duplicate event ids (e1, e1)",                setp(["events", 1, "id"], "e1")),
    ("voice 'v9' not declared in voices",           setp(["events", 0, "voice"], "v9")),
    ("degree 2 on an E in A minor (pitch says 5)",  setp(["events", 0, "harmony", "degree"], 2)),
    ("chord 'banana'",                              setp(["events", 0, "harmony", "chord"], "banana")),
    ("tonic 'H', mode 'sad'",                       setp(["tonality"], {"tonic": "H", "mode": "sad"})),
    ("octave 9999",                                 setp(["events", 0, "pitch", "octave"], 9999)),
    ("extension targets non-existent event e99",    setp(["extensions", "interpretation", "e99"], {"emotion": "x"})),
    ("non-reduced fraction at = [2,2]",             setp(["events", 1, "at"], [2, 2])),
]
for name, f in cases_A:
    print(f"  {'ACCEPTED (gap)' if valid(mut(f)) else 'rejected'}  {name}")

print("\n== B. Legitimate music: should be VALID ==")
cases_B = [
    ("quarter-tone flat (Persian koron) accidental -0.5",  setp(["events", 0, "pitch", "accidental"], -0.5)),
    ("unpitched percussion (no pitch)",                     lambda d: d["events"][0].pop("pitch")),
    ("6/8 with dotted-quarter tempo unit",                  setp(["tempo"], {"bpm": 60, "unit": "dotted_quarter"})),
    ("tempo given as a list of changes",                    setp(["tempo"], [{"at": [0, 1], "bpm": 90, "unit": "quarter"}])),
    ("triple-flat (exists in some repertoire)",             setp(["events", 0, "pitch", "accidental"], -3)),
    ("0.3 file with one new optional event field",          lambda d: (d.__setitem__("spec", "open-music-core/0.3"), d["events"][0].__setitem__("tie", True))),
    ("velocity / dynamics on a note",                       setp(["events", 0, "velocity"], 92)),
]
for name, f in cases_B:
    print(f"  {'accepted' if valid(mut(f)) else 'REJECTED (gap)'}  {name}")

print("\n== C. Ambiguity probes (both readings fit the spec text) ==")
# C1: what is a 'beat'?
bpm, unit = 60, "half"
at = F(2, 1)
unit_in_quarters = {"whole": 4, "half": 2, "quarter": 1, "eighth": F(1, 2)}[unit]
r_quarter = at / unit_in_quarters * 60 / bpm          # beat = quarter note
r_tempo = at * 60 / bpm                               # beat = tempo unit
print(f"  C1 4/4, tempo {bpm} per {unit}, event at [2,1]:")
print(f"     beat = quarter note -> {float(r_quarter)} s ; beat = tempo unit -> {float(r_tempo)} s")
at68 = F(3, 1)
print(f"     6/8, tempo 60 per quarter, at [3,1]: beat=quarter -> 3.0 s ; beat=meter denominator (eighth) -> 1.5 s")

# C2: harmony.degree: scale degree of the note in the key, or chord-tone of the chord?
steps = "CDEFGAB"
def letter_dist(root, note):
    return (steps.index(note) - steps.index(root)) % 7 + 1
print("  C2 example notes, degree under two readings (tonic A, chord root A):")
for e in base["events"]:
    s = e["pitch"]["step"]
    print(f"     {e['id']} {s}: stored={e['harmony']['degree']}  scale-degree-in-key={letter_dist('A', s)}  chord-tone-of-Am={letter_dist('A', s)}")
print(f"     counterexample E over chord C in A minor: scale-degree={letter_dist('A','E')}  chord-tone={letter_dist('C','E')}")

# C3: omitted accidental: natural, or 'as the key signature says'?
semis = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
print("  C3 tonality F major, pitch {step:B, octave:4} with no accidental:")
print(f"     omitted = natural -> MIDI {12*(4+1)+semis['B']} ; omitted = key signature -> MIDI {12*(4+1)+semis['B']-1}")

# C4: written or sounding pitch?
print("  C4 voice instrument_hint 'clarinet in Bb', pitch D5:")
print(f"     sounding -> MIDI {12*6+2} ; written (sounds a major 2nd lower) -> MIDI {12*6+2-2}")

# C5: canonical form: same instant, different JSON
print(f"  C5 [1,2] vs [2,4]: equal as numbers ({F(1,2)==F(2,4)}), different bytes ({json.dumps([1,2])!r} vs {json.dumps([2,4])!r})")
