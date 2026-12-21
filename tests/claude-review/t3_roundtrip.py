"""Test 3: minimal reference converters, OMC <-> MIDI and OMC -> MusicXML -> OMC.
Assumption stated up front: 'at'/'duration' are counted in quarter notes (the spec does not say)."""
import json, sys, copy, math, io, os, tempfile
from fractions import Fraction as F
from functools import reduce
import mido
from jsonschema import Draft202012Validator

REPO = sys.argv[1]
OUT = sys.argv[2]
schema = json.load(open(f"{REPO}/schema/0.2/schema.json"))
V = Draft202012Validator(schema)
base = json.load(open(f"{REPO}/examples/example-phrase.omc.json"))

SEMI = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
def to_midi(p):
    return 12 * (p["octave"] + 1) + SEMI[p["step"]] + p.get("accidental", 0)

SHARP_SPELL = [("C",0),("C",1),("D",0),("D",1),("E",0),("F",0),("F",1),("G",0),("G",1),("A",0),("A",1),("B",0)]
def from_midi(n):
    step, acc = SHARP_SPELL[n % 12]
    return {"step": step, "octave": n // 12 - 1, "accidental": acc}

UNIT_Q = {"whole": F(4), "half": F(2), "quarter": F(1), "eighth": F(1, 2)}

def omc_to_midi(doc, ppq):
    us_per_quarter = round(60_000_000 / (doc["tempo"]["bpm"] * UNIT_Q[doc["tempo"]["unit"]]))
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("set_tempo", tempo=us_per_quarter, time=0))
    tr.append(mido.MetaMessage("time_signature", numerator=doc["meter"]["numerator"],
                               denominator=doc["meter"]["denominator"], time=0))
    msgs, rounding = [], []
    for e in doc["events"]:
        on, off = F(*e["at"]) * ppq, (F(*e["at"]) + F(*e["duration"])) * ppq
        for exact in (on, off):
            if exact.denominator != 1:
                rounding.append((e["id"], float(exact)))
        n = to_midi(e["pitch"])
        msgs.append((round(on), 1, "note_on", n))
        msgs.append((round(off), 0, "note_off", n))
    msgs.sort()
    t = 0
    for tick, _, kind, n in msgs:
        tr.append(mido.Message(kind, note=n, velocity=64, time=tick - t)); t = tick
    mf = mido.MidiFile(ticks_per_beat=ppq); mf.tracks.append(tr)
    return mf, rounding

def midi_to_omc(mf):
    ppq = mf.ticks_per_beat
    t, open_, evs = 0, {}, []
    for m in mf.tracks[0]:
        t += m.time
        if m.type == "note_on" and m.velocity > 0:
            open_[m.note] = t
        elif m.type in ("note_off", "note_on"):
            s = open_.pop(m.note)
            evs.append({"at": F(s, ppq), "duration": F(t - s, ppq), "pitch": from_midi(m.note)})
    evs.sort(key=lambda e: e["at"])
    return evs

def summarize(evs):
    return [(str(F(*e["at"]) if isinstance(e["at"], list) else e["at"]),
             str(F(*e["duration"]) if isinstance(e["duration"], list) else e["duration"]),
             f'{e["pitch"]["step"]}{"#"*max(0,e["pitch"].get("accidental",0))}{"b"*max(0,-e["pitch"].get("accidental",0))}{e["pitch"]["octave"]}')
            for e in evs]

def mkdoc(events, tonic="A", mode="harmonic_minor"):
    d = copy.deepcopy(base)
    d["tonality"] = {"tonic": tonic, "mode": mode}
    d["events"] = [{"id": f"e{i+1}", "voice": "v1", "at": a, "duration": du,
                    "pitch": {"step": s, "octave": o, "accidental": acc}} for i, (a, du, s, o, acc) in enumerate(events)]
    d.pop("extensions", None)
    assert V.is_valid(d), list(V.iter_errors(d))
    return d

print("== MIDI round trip ==")
cases = {
    "example-phrase (as shipped)": base,
    "F minor: Ab4 then G4 (spelling)": mkdoc([([0,1],[1,1],"A",4,-1), ([1,1],[1,1],"G",4,0)], "F", "natural_minor"),
    "triplet eighths [1,3]": mkdoc([([0,1],[1,3],"A",4,0), ([1,3],[1,3],"B",4,0), ([2,3],[1,3],"C",5,0)]),
    "septuplet [1,7] at PPQ 480": mkdoc([([k,7],[1,7],"A",4,0) for k in range(7)]),
}
for name, doc in cases.items():
    mf, rounding = omc_to_midi(doc, 480)
    back = midi_to_omc(mf)
    a, b = summarize(doc["events"]), summarize(back)
    print(f"  {name}: {'LOSSLESS core' if a == b else 'CHANGED'}")
    if a != b:
        for x, y in zip(a, b):
            if x != y: print(f"     {x} -> {y}")
    if rounding:
        print(f"     ticks rounded for {len(rounding)} boundaries, e.g. {rounding[1]}")
    lost = [k for k in ("tonality",) if k in doc] + (["harmony"] if any("harmony" in e for e in doc["events"]) else []) \
         + (["extensions"] if "extensions" in doc else []) + ["voices.instrument_hint", "event ids"]
    print(f"     not carried by MIDI: {', '.join(lost)}")
    if name.startswith("example"):
        mf.save(os.path.join(OUT, "example-phrase.mid"))

# exact PPQ via LCM of denominators
doc = cases["septuplet [1,7] at PPQ 480"]
dens = [F(*e[k]).denominator for e in doc["events"] for k in ("at", "duration")]
need = reduce(lambda a, b: a * b // math.gcd(a, b), dens + [480])
mf, rounding = omc_to_midi(doc, need)
print(f"  septuplet with PPQ=lcm(480, denominators)={need}: rounding={len(rounding)}, "
      f"round trip {'LOSSLESS core' if summarize(doc['events']) == summarize(midi_to_omc(mf)) else 'CHANGED'}")
print(f"  MIDI PPQ ceiling is 32767; lcm for denominators 7,9,11,13 with 480 = {reduce(lambda a,b:a*b//math.gcd(a,b), [480,7,9,11,13])}")

print("\n== MusicXML via music21 ==")
from music21 import stream, note, meter as m21meter, tempo as m21tempo, converter, pitch as m21pitch
def omc_to_m21(doc):
    s = stream.Part()
    s.insert(0, m21meter.TimeSignature(f'{doc["meter"]["numerator"]}/{doc["meter"]["denominator"]}'))
    s.insert(0, m21tempo.MetronomeMark(number=doc["tempo"]["bpm"]))
    for e in doc["events"]:
        p = e["pitch"]; acc = p.get("accidental", 0)
        name = p["step"] + {-2: "--", -1: "-", 0: "", 1: "#", 2: "##"}[acc] + str(p["octave"])
        n = note.Note(name); n.quarterLength = F(*e["duration"])
        s.insert(F(*e["at"]), n)
    return s
for name, doc in cases.items():
    xml = omc_to_m21(doc).write("musicxml", fp=os.path.join(OUT, f"rt_{abs(hash(name))}.musicxml"))
    back = converter.parse(xml).flatten().notes
    got = [(str(F(n.offset).limit_denominator(1000)), str(F(n.quarterLength).limit_denominator(1000)),
            n.pitch.step + ("#"*max(0,int(n.pitch.alter))) + ("b"*max(0,-int(n.pitch.alter))) + str(n.pitch.octave)) for n in back]
    print(f"  {name}: {'LOSSLESS core' if got == summarize(doc['events']) else 'CHANGED'}")
    if name.startswith("example"):
        import shutil; shutil.copy(xml, os.path.join(OUT, "example-phrase.musicxml"))

# MusicXML can hold a quarter-tone; can OMC 0.2?
n = note.Note("E4"); n.pitch.accidental = m21pitch.Accidental("half-flat")
p = stream.Part(); p.append(n)
xml = p.write("musicxml", fp=os.path.join(OUT, "koron.musicxml"))
alter = [l.strip() for l in open(xml) if "<alter>" in l]
print(f"  MusicXML quarter-tone E-koron: {alter[0]} -> OMC 0.2 accidental -0.5 valid? "
      f"{V.is_valid(mkdoc([([0,1],[1,1],'E',4,0)]) | {'events':[{'id':'k','at':[0,1],'duration':[1,1],'pitch':{'step':'E','octave':4,'accidental':-0.5}}]})}")
