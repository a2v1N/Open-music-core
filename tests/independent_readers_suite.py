"""Read OMC exchange files using independent Mido and Music21 engines.

Run: python tests/independent_readers_suite.py
Install: python -m pip install -r requirements.txt -r requirements-independent-test.txt
The pinned readers are test-only. This tests musical facts, not sound or engraving.
"""
from collections import Counter
import copy
from fractions import Fraction
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
import random
import re
import sys

import mido
from music21 import chord, converter, corpus, key, meter, note, stream, tempo
from music21.musicxml.m21ToXml import GeneralObjectExporter
from music21.musicxml.xmlToM21 import MusicXMLImportException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from omc_validate import load_document, validate_document
from omc_interop import ConversionError
from omc_interop.midi import export_midi, import_midi
from omc_interop.musicxml import export_musicxml, import_musicxml
from musicxml_xsd_suite import regression_cases, generated_cases
from test_interchange import score, note as omc_note, drum

SEMITONES = dict(C=0,D=2,E=4,F=5,G=7,A=9,B=11)
MAJOR_KEYS = ("Cb","Gb","Db","Ab","Eb","Bb","F","C","G","D","A","E","B","F#","C#")
MINOR_KEYS = ("Abm","Ebm","Bbm","Fm","Cm","Gm","Dm","Am","Em","Bm","F#m","C#m","G#m","D#m","A#m")


def require_equal(actual, expected, label):
    if actual != expected:
        if isinstance(actual, Counter) and isinstance(expected, Counter):
            raise AssertionError(f"{label}: missing {list((expected-actual).items())[:3]}, "
                                 f"unexpected {list((actual-expected).items())[:3]}")
        raise AssertionError(f"{label}: actual {actual!r} != expected {expected!r}")


def frac(pair):
    return Fraction(*map(int,pair))


def as_pair(q):
    q = Fraction(q)
    return [q.numerator,q.denominator]


def ql(value):
    """Music21 uses both Fractions and floats. Recover the supported grid
    (<= 1e6) from float representation only when the error is <= 1e-9 QN.
    Fraction and integer source values remain exact."""
    if isinstance(value,float):
        q=Fraction(value).limit_denominator(1_000_000)
        if abs(float(q)-value)>1e-9:
            raise AssertionError(f"Music21 value outside supported rational precision: {value}")
        return q
    return Fraction(value)


def expected_written(doc):
    spans=Counter()
    rest_duration=Fraction()
    for e in doc["events"]:
        if "pitch" in e:
            p=e["pitch"]
            payload=(p["step"],int(p["octave"]),frac(p.get("alter",[0,1])))
        elif "unpitched" in e:
            payload=("unpitched",)
        else:
            rest_duration+=frac(e["duration"])
            continue
        spans[(frac(e["at"]),frac(e["duration"]),payload)]+=1
    return spans,rest_duration


def written_pitch(p):
    return (p.step,p.octave,ql(p.accidental.alter if p.accidental else 0)+ql(p.microtone.cents)/100)


def read_music21(s):
    """Extract absolute onsets and durations from Music21's parsed objects.

    Join ties only in the *same* part/lane/pitch. The library's general
    stripTies() helper can join or split unrelated notes in overlapping voices;
    keeping Music21's parsed voice identity avoids that ambiguity.
    Instrument names of unpitched objects are not compared by this reader.
    """
    spans=Counter()
    rest_duration=Fraction()
    for part in s.parts:
        pending={}
        for measure in part.getElementsByClass(stream.Measure):
            for n in measure.recurse().notesAndRests:
                at=ql(measure.offset)+ql(n.getOffsetInHierarchy(measure))
                duration=ql(n.duration.quarterLength)
                if isinstance(n,note.Rest):
                    if not n.style.hideObjectOnPrint:
                        rest_duration+=duration
                    continue
                voice=n.getContextByClass(stream.Voice)
                lane=str(voice.id) if voice is not None else "1"
                components=n.notes if isinstance(n,chord.ChordBase) else [n]
                for component in components:
                    payload=("unpitched",) if isinstance(component,note.Unpitched) else written_pitch(component.pitch)
                    tie=getattr(getattr(component,"tie",None),"type",None)
                    k=(lane,payload)
                    start=at
                    length=duration
                    if tie in ("stop","continue"):
                        if k not in pending:
                            raise AssertionError(f"Music21 orphan tie: {k} at {at}")
                        start,prior=pending.pop(k)
                        require_equal(start+prior,at,"Noncontiguous Music21 tie")
                        length+=prior
                    if tie in ("start","continue"):
                        if k in pending:
                            raise AssertionError(f"Music21 overlapping tie: {k}")
                        pending[k]=(start,length)
                    else:
                        spans[(start,length,payload)]+=1
        require_equal(pending,{},"Unclosed Music21 ties")
    return spans,rest_duration


def check_music21_timeline(s,doc,assume_defaults=False):
    first=s.parts[0].flatten()
    actual_meter=[(ql(m.offset),int(m.numerator),int(m.denominator))
                  for m in first.getElementsByClass(meter.TimeSignature)]
    if assume_defaults and not any(m[0]==0 for m in actual_meter):
        actual_meter.insert(0,(Fraction(0),4,4))
    expected_meter=[(frac(m["at"]),int(m["numerator"]),int(m["denominator"]))
                    for m in doc["timeline"]["meter"]]
    # OMC restates a meter to start a new bar after a pickup or split bar. The
    # meter itself is unchanged there, so compare the points where it changes.
    changes=lambda marks:[m for i,m in enumerate(marks) if not i or m[1:]!=marks[i-1][1:]]
    require_equal(changes(actual_meter),changes(expected_meter),"Music21 meter")
    actual_key=[(ql(k.offset),int(k.sharps),getattr(k,"mode",None))
                for k in first.getElementsByClass(key.KeySignature)]
    expected_key=[(frac(k["at"]),int(k["fifths"]),k.get("mode")) for k in doc["timeline"].get("key_signature",[])]
    require_equal(actual_key,expected_key,"Music21 key")
    actual_tempo=[(ql(t.offset),Fraction(str(t.getQuarterBPM())))
                  for t in first.getElementsByClass(tempo.MetronomeMark)]
    if assume_defaults and not any(t[0]==0 for t in actual_tempo):
        actual_tempo.insert(0,(Fraction(0),Fraction(120)))
    expected_tempo=[(frac(t["at"]),frac(t["bpm"])*frac(t["beat"])) for t in doc["timeline"]["tempo"]]
    require_equal([x[0] for x in actual_tempo],[x[0] for x in expected_tempo],"Music21 tempo positions")
    for (_,actual),(_,expected) in zip(actual_tempo,expected_tempo):
        # MusicXML may quantise a non-terminating BPM to nine decimal places.
        # Include <1e-8 BPM numerical tolerance for Music21's float parsing.
        if abs(actual-expected)>Fraction(1,100_000_000):
            raise AssertionError(f"Music21 quarter BPM {actual} != {expected}")


def read_xml(data):
    return converter.parseData(data.decode("utf-8"),format="musicxml")


def check_music21_export(doc):
    xml,report=export_musicxml(doc)
    parsed=read_xml(xml)
    a,r=read_music21(parsed)
    expected,rest=expected_written(doc)
    require_equal(a,expected,"Music21 written pitches and exact sounding spans")
    require_equal(r,rest,"Music21 explicit visible rest duration")
    check_music21_timeline(parsed,doc)


def validate_import(d):
    require_equal(validate_document(d),[],"Imported OMC validation")


def check_music21_source(xml,compare_rests=True):
    source=read_xml(xml)
    expected,rest=read_music21(source)
    doc,_=import_musicxml(xml)
    validate_import(doc)
    actual,actual_rest=expected_written(doc)
    require_equal(actual,expected,"Music21-authored sounding spans in OMC import")
    if compare_rests:
        require_equal(actual_rest,rest,"Music21-authored explicit rest duration")
    # Missing initial meter/tempo are the OMC profile's disclosed defaults.
    check_music21_timeline(source,doc,assume_defaults=True)
    check_music21_export(doc)
    return doc


def music21_authored_cases():
    for i in range(10):
        s=stream.Score()
        for j in range(1+(i%2)):
            p=stream.Part()
            p.id=f"v{j}"
            m=stream.Measure(number=1)
            m.insert(0,meter.TimeSignature("4/4"))
            m.insert(0,key.KeySignature(i%5-2))
            if j==0:m.insert(0,tempo.MetronomeMark(number=80+i))
            m.insert(0,note.Note("C4",quarterLength=1))
            m.insert(1,chord.Chord(["E4","G4"],quarterLength=1))
            m.insert(2,note.Rest(quarterLength=1))
            m.insert(3,note.Note("D-4",quarterLength=1))
            p.append(m)
            s.insert(0,p)
        yield f"music21-authored-{i}",GeneralObjectExporter(s).parse()


def midi_number(p):
    n=12*(int(p["octave"])+1)+SEMITONES[p["step"]]+frac(p.get("alter",[0,1]))
    if n.denominator!=1 or not 0<=n<=127:
        raise AssertionError(f"Test expects discrete MIDI pitch, got {p}")
    return int(n)


def project_midi_omc(doc):
    spans=Counter()
    velocities=doc.get("extensions",{}).get("omc.midi/0.1",{}).get("events",{})
    for e in doc["events"]:
        if "pitch" in e:
            payload=(False,midi_number(e["pitch"]))
        elif "unpitched" in e:
            match=re.fullmatch(r"midi-percussion:([0-9]+)",e["unpitched"]["sound"])
            if not match:raise AssertionError(f"Test expects MIDI percussion label: {e}")
            payload=(True,int(match[1]))
        else:continue
        velocity=velocities.get(e["id"],{}).get("velocity",80)
        spans[(frac(e["at"]),frac(e["duration"]),payload,velocity)]+=1
    timeline=doc["timeline"]
    meters={frac(m["at"]):(int(m["numerator"]),int(m["denominator"])) for m in timeline["meter"]}
    tempos={frac(t["at"]):round(Fraction(60_000_000)/(frac(t["bpm"])*frac(t["beat"]))) for t in timeline["tempo"]}
    keys={frac(k["at"]):(MINOR_KEYS if k.get("mode")=="minor" else MAJOR_KEYS)[int(k["fifths"])+7]
          for k in timeline.get("key_signature",[])}
    return spans,meters,tempos,keys


def read_mido(data):
    """Mido decodes file messages; independently accumulate exact PPQ spans."""
    mid=mido.MidiFile(file=BytesIO(data))
    require_equal(mid.type in (0,1),True,"Mido SMF format")
    spans=Counter()
    meters={};tempos={};keys={}
    for track in mid.tracks:
        tick=0
        active={}
        for msg in track:
            tick+=msg.time
            at=Fraction(tick,mid.ticks_per_beat)
            if msg.type=="time_signature":
                meters[at]=(msg.numerator,msg.denominator)
            elif msg.type=="set_tempo":
                tempos[at]=msg.tempo
            elif msg.type=="key_signature":
                keys[at]=msg.key
            elif msg.type=="note_on" and msg.velocity>0:
                k=(msg.channel,msg.note)
                if k in active:raise AssertionError(f"Overlapping Mido note {k}")
                active[k]=(at,msg.velocity)
            elif msg.type=="note_off" or (msg.type=="note_on" and msg.velocity==0):
                start,velocity=active.pop((msg.channel,msg.note))
                spans[(start,at-start,(msg.channel==9,msg.note),velocity)]+=1
        require_equal(active,{},"Unclosed Mido notes")
    meters.setdefault(Fraction(0),(4,4))
    tempos.setdefault(Fraction(0),500000)
    return spans,meters,tempos,keys


def midi_export_cases():
    yield "canonical-example",load_document(ROOT/"examples/example-phrase-0.4.omc.json")
    rng=random.Random(22122026)
    for i in range(100):
        grid=(1,2,3,5,7,11)[i%6]
        voices=[{"id":"v1"},{"id":"v2"},{"id":"drums"}]
        events=[]
        velocities={}
        for j in range(6+i%7):
            at=Fraction(j,grid)
            d=Fraction(1,grid)
            eid=f"e{j}"
            if j%4==3:
                e=drum(eid,at=as_pair(at),duration=as_pair(d),sound=f"midi-percussion:{35+j%6}",voice="drums")
            else:
                e=omc_note(eid,at=as_pair(at),duration=as_pair(d),step=rng.choice("CDEFGAB"),
                           octave=2+i%5,alter=(rng.choice([-1,0,1]),1),voice=f"v{1+j%2}")
            events.append(e)
            velocities[eid]={"velocity":1+rng.randrange(127)}
        doc=score(events,voices)
        doc["id"]=f"mido-{i:03d}"
        doc["extensions"]={"omc.midi/0.1":{"events":velocities}}
        doc["timeline"]["meter"][0].update(numerator=2+i%7,denominator=(2,4,8,16)[i%4])
        doc["timeline"]["tempo"][0]["bpm"]=[61+i,1]
        doc["timeline"]["tempo"].append(dict(at=[1,2],bpm=[201,2],beat=[1,1]))
        doc["timeline"]["key_signature"]=[dict(at=[0,1],fifths=i%15-7,mode="major" if i%2 else "minor")]
        yield doc["id"],doc


def midi_source_cases():
    """Independent writer; both formats 0 and 1, several PPQs and channels."""
    for i in range(20):
        mid=mido.MidiFile(type=i%2,ticks_per_beat=(96,120,480,960,3360)[i%5])
        conductor=mido.MidiTrack()
        mid.tracks.append(conductor)
        conductor.append(mido.MetaMessage("time_signature",numerator=4,denominator=4))
        conductor.append(mido.MetaMessage("set_tempo",tempo=600000+i))
        conductor.append(mido.MetaMessage("key_signature",key=MINOR_KEYS[i%15]))
        track=conductor if mid.type==0 else mido.MidiTrack()
        if mid.type==1:mid.tracks.append(track)
        channel=9 if i%3==0 else i%8
        for j in range(5):
            pitch=50+j
            track.append(mido.Message("note_on",channel=channel,note=pitch,velocity=20+i+j,time=0 if j==0 else 1))
            if j%2:
                track.append(mido.Message("note_on",channel=channel,note=pitch,velocity=0,time=mid.ticks_per_beat//3))
            else:
                track.append(mido.Message("note_off",channel=channel,note=pitch,velocity=10,time=mid.ticks_per_beat//3))
        buf=BytesIO()
        mid.save(file=buf)
        yield f"mido-authored-{i:02d}",buf.getvalue()


def main():
    print(f"Independent readers: music21={version('music21')}; mido={version('mido')}")
    counts=Counter()
    failures=[]
    def run(group,label,fn):
        try:
            fn()
            counts[group]+=1
        except Exception as e:
            failures.append((group,label,f"{type(e).__name__}: {e}"))
    for label,doc in list(regression_cases())+list(generated_cases()):
        if label.startswith("xsd-microtones-"):
            # MusicXML supports finite decimal alterations, but pinned Music21
            # rejects +/-0.25 semitone. Do NOT alter the original OMC export.
            def known_limit(d=doc):
                xml,_=export_musicxml(d)
                try:
                    read_xml(xml)
                except MusicXMLImportException as exc:
                    if "incorrect accidental 0.25" not in str(exc):raise
                else:
                    raise AssertionError("Known-limit behavior changed; review this profile")
            run("music21-known-limit",label,known_limit)
            variant=copy.deepcopy(doc)
            for e in variant["events"]:
                if e.get("pitch",{}).get("alter")==[1,4]:
                    e["pitch"]["alter"]=[1,2]
            run("music21-export",label+"-half-semitone-variant",lambda d=variant:check_music21_export(d))
        else:
            run("music21-export",label,lambda d=doc:check_music21_export(d))
    for name in ("example-phrase.musicxml","koron.musicxml"):
        run("music21-historical",name,lambda n=name:check_music21_source((ROOT/"tests/claude-review/out"/n).read_bytes()))
    for label,xml in music21_authored_cases():
        run("music21-authored",label,lambda x=xml:check_music21_source(x))
    # Public-domain Bach compositions in Music21's packaged corpus. Scores
    # are read from the installed package, never redistributed in this repo;
    # repeat expansion is explicit, as required by the linear OMC profile.
    for name,expand in (("bach/bwv66.6",False),("bach/bwv269",True),("bach/bwv347",True)):
        def corpus_check(n=name,expand_repeats=expand):
            s=corpus.parse(n)
            if expand_repeats:s=s.expandRepeats()
            check_music21_source(GeneralObjectExporter(s).parse(),compare_rests=False)
        run("music21-corpus",name,corpus_check)
    for label,doc in midi_export_cases():
        run("mido-export",label,lambda d=doc:require_equal(read_mido(export_midi(d)[0]),project_midi_omc(d),"Mido output"))
    for label,data in midi_source_cases():
        def check_midi_source(x=data):
            doc,_=import_midi(x)
            validate_import(doc)
            require_equal(project_midi_omc(doc),read_mido(x),"Mido-authored import")
            require_equal(read_mido(export_midi(doc)[0]),read_mido(x),"Mido-authored re-export")
        run("mido-authored",label,check_midi_source)
    # A pitch bend must fail; a pedal must be reported as lost. Neither may pass
    # without warning. Construct the messages with independent Mido.
    for msg in (mido.Message("pitchwheel",pitch=100),mido.Message("control_change",control=64,value=127)):
        def reject_midi(message=msg):
            mid=mido.MidiFile(type=0)
            track=mido.MidiTrack([message]);mid.tracks.append(track)
            buf=BytesIO();mid.save(file=buf)
            try:_,report=import_midi(buf.getvalue())
            except ConversionError as exc:
                if message.type!="pitchwheel" or "Pitch bend" not in str(exc):raise
                return
            if message.type=="pitchwheel" or "pedal" not in [n["code"] for n in report.notices]:
                raise AssertionError("MIDI performance message lost without warning")
        run("mido-rejection",msg.type,reject_midi)
    expected={"music21-export":108,"music21-known-limit":10,"music21-historical":2,
              "music21-authored":10,"music21-corpus":3,"mido-export":101,"mido-authored":20,"mido-rejection":2}
    for label,count in expected.items():print(f"{label}: {counts[label]}/{count}")
    for group,label,detail in failures:print(f"FAIL {group} {label}: {detail}",file=sys.stderr)
    if failures or dict(counts)!=expected:
        return 1
    print("PASS: 256 checks (244 compatible cases, 10 known limits of the external reader, 1 OMC rejection and 1 reported loss).")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
