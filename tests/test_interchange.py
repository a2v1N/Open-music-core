"""Executable interoperability and failure-policy tests for both profiles."""
import copy
import io
import zipfile
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from omc_validate import ROOT, extension_errors, load_document, validate_document
from omc_interop import ConversionError
from omc_interop.common import frac, kind
from omc_interop.midi import export_midi, import_midi, pitch_number, MIDI_EXTENSION
from omc_interop.musicxml import export_musicxml, import_musicxml


def score(events,voices=None):
    return dict(spec="open-music-core/0.4",id="fixture",
                timeline=dict(meter=[dict(at=[0,1],numerator=4,denominator=4)],
                              tempo=[dict(at=[0,1],bpm=[120,1],beat=[1,1])]),
                voices=voices or [{"id":"v1"}],events=events)


def note(identifier="a",at=(0,1),duration=(1,1),step="C",octave=4,alter=None,voice="v1"):
    pitch=dict(step=step,octave=octave)
    if alter is not None:pitch["alter"]=list(alter)
    return dict(id=identifier,voice=voice,at=list(at),duration=list(duration),kind="note",pitch=pitch)


def rest(identifier="r",at=(0,1),duration=(1,1),voice="v1"):
    return dict(id=identifier,voice=voice,at=list(at),duration=list(duration),kind="rest")


def drum(identifier="d",at=(0,1),duration=(1,1),sound="midi-percussion:38",voice="v1"):
    return dict(id=identifier,voice=voice,at=list(at),duration=list(duration),kind="unpitched",unpitched=dict(sound=sound))


def signature(doc,midi=False):
    def pitch(e):
        if "pitch" in e:
            p=e["pitch"]
            return pitch_number(p) if midi else (p["step"],p["octave"],frac(p.get("alter",[0,1])))
        if "unpitched" in e:return e["unpitched"]["sound"]
        return ""
    return sorted((frac(e["at"]),frac(e["duration"]),kind(e),pitch(e)) for e in doc["events"])


def midi_file(track_bytes,division=480,fmt=0):
    # Independent fixture constructor; does not use converter's track/VLQ writer.
    return b"MThd"+struct.pack(">IHHH",6,fmt,1,division)+b"MTrk"+struct.pack(">I",len(track_bytes))+track_bytes


def xml_score(measure_content,attrs=''):
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Solo</part-name>'
            '</score-part></part-list><part id="P1"><measure number="1" '+attrs+'>'+measure_content+
            '</measure></part></score-partwise>').encode()


def note_xml(body, duration="4", extra=""):
    return "<note>"+body+"<duration>"+duration+"</duration>"+extra+"</note>"


class MIDIInterchange(unittest.TestCase):
    def test_original_example_roundtrip_and_tempo_loss(self):
        doc=load_document(ROOT/"examples/example-phrase-0.4.omc.json")
        data,r=export_midi(doc);other,i=import_midi(data)
        self.assertEqual(signature(doc,True),signature(other,True))
        self.assertEqual(validate_document(other),[])
        self.assertEqual(other["timeline"]["key_signature"],doc["timeline"]["key_signature"])
        self.assertEqual(frac(other["timeline"]["tempo"][0]["bpm"]),Fraction(60_000_000,666667))
        self.assertIn("tempo-quantisation",[n["code"] for n in r.notices])
        self.assertIn("extension-not-exported",[n["code"] for n in r.notices])

    def test_septuplets_exact(self):
        doc=score([note(str(i),at=(i,7),duration=(1,7)) for i in range(7)])
        doc["events"][0]["at"]=[0,1]
        data,_=export_midi(doc);result,_=import_midi(data)
        self.assertEqual(struct.unpack(">H",data[12:14])[0]%7,0)
        self.assertEqual(signature(result,True),signature(doc,True))

    def test_polyphonic_voices_and_percussion(self):
        doc=score([note("m",duration=(2,1)),note("h",step="E",voice="v2"),drum("d",at=(1,1),voice="v3")],
                  [{"id":"v1"},{"id":"v2"},{"id":"v3"}])
        data,_=export_midi(doc);result,_=import_midi(data)
        self.assertEqual(signature(result,True),signature(doc,True))
        self.assertEqual(len(result["voices"]),3)

    def test_tempo_and_meter_changes(self):
        doc=score([note(duration=(6,1))])
        doc["timeline"]["tempo"].append(dict(at=[3,2],bpm=[100,1],beat=[3,2]))
        doc["timeline"]["meter"].append(dict(at=[4,1],numerator=6,denominator=8))
        data,_=export_midi(doc);result,_=import_midi(data)
        self.assertEqual(result["timeline"]["meter"],doc["timeline"]["meter"])
        self.assertEqual(result["timeline"]["tempo"][1],dict(at=[3,2],bpm=[150,1],beat=[1,1]))

    def test_explicit_rest_report(self):
        doc=score([rest(duration=(2,1)),note(at=(2,1))])
        data,r=export_midi(doc);result,_=import_midi(data)
        self.assertEqual(len(result["events"]),1)
        self.assertEqual(result["events"][0]["at"],[2,1])
        self.assertIn("rest-not-explicit",[n["code"] for n in r.notices])

    def test_unsupported_microtone_fails(self):
        with self.assertRaisesRegex(ConversionError,"no pitch rounding"):
            export_midi(score([note(alter=(-1,2))]))

    def test_enharmonic_loss_and_integer_pitch(self):
        doc=score([note(step="D",alter=(-1,1))])
        data,r=export_midi(doc);d,_=import_midi(data)
        self.assertEqual(d["events"][0]["pitch"],dict(step="C",octave=4,alter=[1,1]))
        self.assertIn("enharmonic-spelling",[n["code"] for n in r.notices])

    def test_velocity_preserved(self):
        doc=score([note()])
        doc["extensions"]={MIDI_EXTENSION:{"events":{"a":{"velocity":97}}}}
        data,r=export_midi(doc);d,_=import_midi(data)
        self.assertEqual(d["extensions"][MIDI_EXTENSION]["events"]["e1"]["velocity"],97)
        self.assertNotIn("default-velocity",[n["code"] for n in r.notices])

    def test_independent_smf_running_status(self):
        # 480 PPQ; one C4 note 240 ticks, next E4 after 120 ticks.
        data=midi_file(bytes.fromhex("00ff510307a120 00903c46 81703c00 784040 81704000 00ff2f00"))
        d,r=import_midi(data)
        self.assertEqual(signature(d,True),[(Fraction(0),Fraction(1,2),"note",60),(Fraction(3,4),Fraction(1,2),"note",64)])
        self.assertIn("default-meter",[n["code"] for n in r.notices])

    def test_exact_boundary_same_note(self):
        doc=score([note("a"),note("b",at=(1,1))])
        self.assertEqual(signature(import_midi(export_midi(doc)[0])[0],True),signature(doc,True))

    def test_same_pitch_overlap_rejected(self):
        with self.assertRaisesRegex(ConversionError,"Overlapping"):
            export_midi(score([note("a",duration=(2,1)),note("b",at=(1,1))]))

    def test_pitch_bend_rejected(self):
        data=midi_file(bytes.fromhex("00e00050 00ff2f00"))
        with self.assertRaisesRegex(ConversionError,"Pitch bend"):import_midi(data)
        # 0x2000 is the centre: no bend at all.
        import_midi(midi_file(bytes.fromhex("00e00040 00ff2f00")))

    def test_pedal_is_reported_and_key_presses_stay_exact(self):
        d,r=import_midi(midi_file(bytes.fromhex("00b0407f 00903c40 8360803c40 00b04000 00ff2f00")))
        self.assertEqual(d["events"][0]["duration"],[1,1])
        self.assertIn("pedal",[n["code"] for n in r.notices])

    def test_all_notes_off(self):
        import_midi(midi_file(bytes.fromhex("00b07b00 00b07900 00ff2f00")))
        with self.assertRaisesRegex(ConversionError,"cuts sounding notes"):
            import_midi(midi_file(bytes.fromhex("00903c40 60b07b00 60803c40 00ff2f00")))

    def test_repeated_marker_and_trailing_silence(self):
        d,r=import_midi(midi_file(bytes.fromhex("00ff510307a120 00ff51030f4240 00903c40 8360803c40 8360ff2f00")))
        self.assertEqual([m["bpm"] for m in d["timeline"]["tempo"]],[[60,1]])
        self.assertIn("marker-replaced",[n["code"] for n in r.notices])
        self.assertEqual(d["timeline"]["end"],[2,1])
        self.assertEqual(import_midi(export_midi(d)[0])[0]["timeline"]["end"],[2,1])

    def test_invalid_midi_rejected(self):
        cases=[b"bad",midi_file(bytes.fromhex("00903c40 00ff2f00")),midi_file(bytes.fromhex("00803c40 00ff2f00")),
               midi_file(bytes.fromhex("00ff2f00"),division=0xe728),midi_file(bytes.fromhex("00ff2f00"),fmt=2),
               midi_file(bytes.fromhex("8080808000ff2f00"))]
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(ConversionError):import_midi(data)

    def test_exact_grid_unrepresentable(self):
        with self.assertRaisesRegex(ConversionError,"Exact time grid"):
            export_midi(score([note(duration=(1,32771))]))

    def test_unknown_percussion_rejected(self):
        with self.assertRaisesRegex(ConversionError,"no instrument guessed"):
            export_midi(score([drum(sound="unknown instrument")]))

    def test_invalid_meter_rejected(self):
        d=score([note()]);d["timeline"]["meter"][0]["denominator"]=3
        with self.assertRaisesRegex(ConversionError,"power-of-two"):export_midi(d)


class XMLInterchange(unittest.TestCase):
    def test_original_example_roundtrip(self):
        d=load_document(ROOT/"examples/example-phrase-0.4.omc.json")
        xml,r=export_musicxml(d);actual,i=import_musicxml(xml)
        self.assertEqual(signature(actual),signature(d))
        self.assertEqual(actual["timeline"],d["timeline"])
        self.assertEqual(validate_document(actual),[])

    def test_independent_reviewer_files(self):
        root=ROOT/"tests/claude-review/out"
        d,_=import_musicxml((root/"example-phrase.musicxml").read_bytes())
        self.assertEqual(len(d["events"]),3)
        k,_=import_musicxml((root/"koron.musicxml").read_bytes())
        self.assertEqual(k["events"][0]["pitch"]["alter"],[-1,2])

    def test_microtones_enharmonic_and_septuplet(self):
        d=score([note("a",duration=(1,7),step="E",alter=(-1,2)),
                 note("b",at=(1,7),duration=(2,7),step="D",alter=(-1,1))])
        xml,_=export_musicxml(d)
        self.assertIn(b"<alter>-0.5</alter>",xml)
        actual,_=import_musicxml(xml)
        self.assertEqual(signature(actual),signature(d))

    def test_nonterminating_alter_rejected(self):
        with self.assertRaisesRegex(ConversionError,"decimal cannot exactly encode"):
            export_musicxml(score([note(alter=(1,3))]))

    def test_octave_minus_one_rejected(self):
        with self.assertRaisesRegex(ConversionError,"octave must be 0..9"):
            export_musicxml(score([note(octave=-1)]))

    def test_tie_over_two_bars_and_polyphony(self):
        d=score([note("tie",at=(3,1),duration=(6,1),step="D"),note("overlap",at=(4,1),duration=(2,1),step="G")])
        xml,r=export_musicxml(d)
        self.assertIn(b'type="start"',xml);self.assertIn(b'type="stop"',xml)
        self.assertEqual(signature(import_musicxml(xml)[0]),signature(d))
        self.assertIn("voice-split",[n["code"] for n in r.notices])

    def test_unpitched_explicit_rest_and_two_voices(self):
        d=score([rest(duration=(2,1)),note(at=(2,1)),drum("d",at=(1,1),sound="snare",voice="v2")],
                [{"id":"v1"},{"id":"v2"}])
        xml,_=export_musicxml(d);result,_=import_musicxml(xml)
        self.assertEqual(signature(result),signature(d))

    def test_rest_cross_bar_is_reported(self):
        d=score([rest(at=(3,1),duration=(3,1))])
        xml,r=export_musicxml(d);actual,_=import_musicxml(xml)
        self.assertEqual(sum(frac(e["duration"]) for e in actual["events"]),Fraction(3))
        self.assertIn("split-rest",[n["code"] for n in r.notices])

    def test_timeline_interior_tempo_and_key_cut(self):
        d=score([note(duration=(7,1))])
        d["timeline"]["tempo"].append(dict(at=[3,2],bpm=[80,1],beat=[3,2]))
        d["timeline"]["key_signature"]=[dict(at=[2,1],fifths=-2,mode="minor")]
        d["timeline"]["meter"].append(dict(at=[4,1],numerator=3,denominator=4))
        xml,r=export_musicxml(d);actual,_=import_musicxml(xml)
        self.assertEqual(signature(actual),signature(d))
        self.assertEqual(actual["timeline"]["meter"],d["timeline"]["meter"])
        self.assertEqual(actual["timeline"]["key_signature"],d["timeline"]["key_signature"])
        self.assertEqual(actual["timeline"]["tempo"][1],dict(at=[3,2],bpm=[120,1],beat=[1,1]))
        self.assertIn(b'sound="yes"',xml)

    def test_independent_chord_backup_forward_and_tempo(self):
        attr='<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
        a=note_xml('<pitch><step>C</step><octave>4</octave></pitch>',extra='<voice>1</voice>')
        b='<note><chord/><pitch><step>E</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note>'
        c=note_xml('<rest/>',extra='<voice>2</voice>')
        direction='<direction><direction-type><words>Fast</words></direction-type><offset sound="yes">2</offset><sound tempo="60"/></direction>'
        data=xml_score(attr+direction+a+b+'<backup><duration>4</duration></backup>'+c+'<forward><duration>12</duration></forward>')
        d,_=import_musicxml(data)
        self.assertEqual(len(d["events"]),3)
        self.assertTrue(all(e["at"]==[0,1] for e in d["events"]))
        self.assertEqual(len(d["voices"]),2)
        self.assertEqual(d["timeline"]["tempo"][1]["at"],[1,2])

    def test_playback_offset_rule(self):
        d,_=import_musicxml(xml_score('<attributes><divisions>4</divisions></attributes>'
                '<direction><direction-type><words>Tempo</words></direction-type><offset>2</offset><sound tempo="60"/></direction>'
                +note_xml('<pitch><step>C</step><octave>4</octave></pitch>')))
        self.assertEqual(d["timeline"]["tempo"],[dict(at=[0,1],bpm=[60,1],beat=[1,1])])

    def test_tempo_metronome_fallback_dotted(self):
        d,_=import_musicxml(xml_score('<attributes><divisions>4</divisions></attributes>'
               '<direction><direction-type><metronome><beat-unit>quarter</beat-unit><beat-unit-dot/><per-minute>80</per-minute></metronome></direction-type></direction>'
               +note_xml('<pitch><step>C</step><octave>4</octave></pitch>')))
        self.assertEqual(d["timeline"]["tempo"][0]["bpm"],[120,1])

    def test_empty_source_score(self):
        d=score([]);xml,_=export_musicxml(d);actual,_=import_musicxml(xml)
        self.assertEqual(actual["events"],[])
        self.assertEqual(actual["timeline"],dict(d["timeline"],end=[4,1]))  # one written, empty bar

    def test_agreed_unmarked_pickup_uses_written_length(self):
        data=b"""<score-partwise version="4.0"><part-list>
        <score-part id="P1"><part-name>A</part-name></score-part>
        <score-part id="P2"><part-name>B</part-name></score-part></part-list>
        <part id="P1"><measure number="0" implicit="no"><attributes><divisions>1</divisions>
        <time><beats>3</beats><beat-type>4</beat-type></time></attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration></note></measure>
        <measure number="1"><note><pitch><step>D</step><octave>4</octave></pitch><duration>3</duration></note></measure></part>
        <part id="P2"><measure number="0" implicit="no"><attributes><divisions>1</divisions>
        <time><beats>3</beats><beat-type>4</beat-type></time></attributes>
        <note><pitch><step>E</step><octave>4</octave></pitch><duration>1</duration></note></measure>
        <measure number="1"><note><pitch><step>F</step><octave>4</octave></pitch><duration>3</duration></note></measure></part>
        </score-partwise>"""
        d,r=import_musicxml(data)
        self.assertEqual([e["at"] for e in d["events"]],[[0,1],[0,1],[1,1],[1,1]])
        self.assertIn("partial-measure-inferred",[n["code"] for n in r.notices])
        # When part spans disagree, the conservative nominal-meter alignment
        # remains in effect, with an inference notice instead of silent padding.
        unequal=data.replace(b"<step>E</step><octave>4</octave></pitch><duration>1",b"<step>E</step><octave>4</octave></pitch><duration>2")
        other,r=import_musicxml(unequal)
        self.assertEqual([e["at"] for e in other["events"]],[[0,1],[0,1],[3,1],[3,1]])
        self.assertIn("measure-padding-inferred",[n["code"] for n in r.notices])

    def test_sparse_parts_preserve_gaps_without_core_rests(self):
        d=score([note("first",at=(1,2),voice="v1"),
                 note("later",at=(17,2),voice="v1"),
                 note("other",at=(25,2),voice="v2")],
                [{"id":"v1"},{"id":"v2"}])
        xml,report=export_musicxml(d)
        root=ET.fromstring(xml)
        spacers=[n for n in root.findall(".//note") if n.get("id","").startswith("omc-spacer-")]
        self.assertTrue(spacers)
        self.assertTrue(all(n.get("print-object")=="no" and n.find("rest") is not None for n in spacers))
        self.assertEqual(len({n.get("id") for n in spacers}),len(spacers))
        actual,import_report=import_musicxml(xml)
        self.assertEqual(signature(actual),signature(d))
        self.assertIn("xml-spacer-rests",[n["code"] for n in report.notices])
        self.assertIn("xml-spacer-rests",[n["code"] for n in import_report.notices])

    def test_unlabelled_hidden_rest_remains_explicit(self):
        raw=xml_score('<attributes><divisions>4</divisions></attributes>'
                      '<note print-object="no"><rest/><duration>4</duration><voice>1</voice></note>')
        d,_=import_musicxml(raw)
        self.assertEqual(len(d["events"]),1)
        self.assertEqual(d["events"][0]["kind"],"rest")

    def test_spacer_label_does_not_discard_pitched_or_visible_notes(self):
        raw=xml_score('<attributes><divisions>4</divisions></attributes>'
                      '<note id="omc-spacer-P1-M1-V1-N1" print-object="no">'
                      '<pitch><step>C</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note>'
                      '<note id="omc-spacer-P1-M1-V1-N2"><rest/><duration>4</duration><voice>1</voice></note>')
        d,_=import_musicxml(raw)
        self.assertEqual([kind(e) for e in d["events"]],["note","rest"])

    def test_key_mode_labels_do_not_block_an_agreed_signature(self):
        def part(pid,fifths,mode):
            label=f"<mode>{mode}</mode>" if mode else ""
            return (f'<part id="{pid}"><measure number="1"><attributes><divisions>1</divisions><key><fifths>{fifths}</fifths>{label}</key></attributes>'
                    '<note><pitch><step>D</step><octave>4</octave></pitch><duration>4</duration></note></measure></part>')
        def parse(*keys):
            names="".join(f'<score-part id="P{i}"><part-name/></score-part>' for i in range(len(keys)))
            return import_musicxml(('<score-partwise version="4.0"><part-list>'+names+'</part-list>'
                                    +"".join(part(f"P{i}",*k) for i,k in enumerate(keys))+'</score-partwise>').encode())
        for keys in (((-1,"minor"),(-1,"major")),((-1,"major"),(-1,"minor"),(-1,"major"))):
            d,r=parse(*keys)
            self.assertEqual(d["timeline"]["key_signature"],[dict(at=[0,1],fifths=-1)])
            self.assertIn("key-mode-conflict",[n["code"] for n in r.notices])
        for keys in (((-1,None),(-1,"minor")),((-1,"minor"),(-1,None))):
            d,r=parse(*keys)
            self.assertEqual(d["timeline"]["key_signature"],[dict(at=[0,1],fifths=-1,mode="minor")])
            self.assertNotIn("key-mode-conflict",[n["code"] for n in r.notices])
        # Truly different signatures belong to the voices of their own parts.
        d,_=parse((-1,"minor"),(0,None))
        self.assertEqual(d["timeline"]["key_signature"],[dict(at=[0,1],fifths=-1,mode="minor",voices=["p1:v1"]),
                                                         dict(at=[0,1],fifths=0,voices=["p2:v1"])])
        again,_=import_musicxml(export_musicxml(d)[0])
        self.assertEqual(again["timeline"]["key_signature"],d["timeline"]["key_signature"])

    def test_invalid_or_unsupported_xml_rejected(self):
        cases=[b"<bad",b"<score-timewise/>",b'<!DOCTYPE score-partwise [<!ENTITY x "value">]><score-partwise/>',
               xml_score('<attributes><transpose><chromatic>0.5</chromatic></transpose></attributes>'),
               b"PK not really a zip",
               xml_score('<note><grace/><unpitched/></note>'),
               xml_score('<backup><duration>1</duration></backup>'),
               xml_score('<barline><repeat direction="backward"/></barline>'),
               xml_score('<direction><direction-type><words>D.C. al Fine</words></direction-type></direction>'+note_xml('<rest/>')),
               xml_score('<direction><direction-type><words>Menuetto da capo</words></direction-type></direction>'+note_xml('<rest/>')),
               xml_score('<sound forward-repeat="yes"/>'+note_xml('<rest/>')),
               xml_score('<attributes><divisions>0</divisions></attributes>')]
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(ConversionError):import_musicxml(data)


class RepeatsAndGraceNotes(unittest.TestCase):
    """Written repeats become linear time; grace notes stay outside core time."""
    FORWARD='<barline location="left"><repeat direction="forward"/></barline>'
    BACKWARD='<barline location="right"><repeat direction="backward"/></barline>'

    @staticmethod
    def ending(numbers,content,backward=False):
        repeat='<repeat direction="backward"/>' if backward else ''
        return (f'<barline location="left"><ending number="{numbers}" type="start"/></barline>'+content+
                f'<barline location="right"><ending number="{numbers}" type="stop"/>{repeat}</barline>')

    @staticmethod
    def bar(step,extra=''):
        return f'<note><pitch><step>{step}</step><octave>4</octave></pitch><duration>4</duration>{extra}</note>'

    @staticmethod
    def source(*parts):
        names="".join(f'<score-part id="P{i}"><part-name/></score-part>' for i in range(len(parts)))
        body="".join(f'<part id="P{i}">'+"".join(
            f'<measure number="{n+1}">'+('<attributes><divisions>1</divisions></attributes>' if not n else '')+m+'</measure>'
            for n,m in enumerate(p))+'</part>' for i,p in enumerate(parts))
        return ('<score-partwise version="4.0"><part-list>'+names+'</part-list>'+body+'</score-partwise>').encode()

    @classmethod
    def parse(cls,*parts):
        return import_musicxml(cls.source(*parts))

    def played(self,*measures):
        d,_=self.parse(measures)
        self.assertEqual([e["at"] for e in d["events"]],[[4*i,1] for i in range(len(d["events"]))])
        return "".join(e["pitch"]["step"] for e in d["events"])

    def test_play_order(self):
        b=self.bar;f=self.FORWARD;r=self.BACKWARD;e=self.ending
        cases=[("ABABC",(b("A"),b("B")+r,b("C"))),
               ("ABCBCD",(b("A"),f+b("B"),b("C")+r,b("D"))),
               # Without a forward sign, a repeat returns to the end of the last one.
               ("AABCBC",(b("A")+r,b("B"),b("C")+r)),
               ("ABACD",(f+b("A"),e("1",b("B"),True),e("2",b("C")),b("D"))),
               ("ABABAC",(f+b("A"),e("1, 2",b("B"),True),e("3",b("C")))),
               # A second ending is not always bracketed.
               ("ABAC",(f+b("A"),e("1",b("B"),True),b("C")))]
        for want,measures in cases:
            with self.subTest(want=want):self.assertEqual(self.played(*measures),want)
        # A later repeat starts after the endings, not at the old forward sign.
        self.assertEqual(self.played(f+b("A"),e("1",b("B"),True),e("2",b("C")),b("D"),b("E")+r),"ABACDEDE")
        times='<barline location="right"><repeat direction="backward" times="3"/></barline>'
        self.assertEqual(self.played(b("A")+times,b("B")),"AAAB")

    def test_unclear_repeats_rejected(self):
        b=self.bar;f=self.FORWARD;r=self.BACKWARD;e=self.ending
        cases=[(f+b("A"),e("1",b("B"),True),e("3",b("C"))),
               (f+b("A"),e("1",b("B"),True),e("1",b("C"))),
               (f+b("A"),e("1",b("B")),e("2",b("C"))),
               (f+b("A"),e("",b("B"),True)),
               (b("A")+'<barline location="middle"><repeat direction="backward"/></barline>'+b("B"),),
               (b("A")+'<barline location="right"><repeat direction="backward" times="999"/></barline>',),
               ('<barline location="left"><ending number="1" type="start"/></barline>'+b("A"),)]
        for measures in cases:
            with self.subTest(measures=measures):
                with self.assertRaises(ConversionError):self.parse(measures)
        with self.assertRaisesRegex(ConversionError,"disagree"):
            self.parse((b("A")+r,b("B")+r),(b("A")+r,b("B")))

    def test_signs_in_one_part_apply_to_all(self):
        d,r=self.parse((self.bar("A")+self.BACKWARD,self.bar("B")),(self.bar("C"),self.bar("D")))
        self.assertEqual("".join(e["pitch"]["step"] for e in d["events"] if e["voice"]=="p2:v1"),"CCD")
        self.assertIn("repeats-expanded",[n["code"] for n in r.notices])

    def test_repeat_restores_tempo_and_meter(self):
        tempo='<sound tempo="60"/>'
        three='<attributes><time><beats>3</beats><beat-type>4</beat-type></time></attributes>'
        short='<note><pitch><step>B</step><octave>4</octave></pitch><duration>3</duration></note>'
        d,_=self.parse((self.bar("A"),three+tempo+short+self.BACKWARD))
        self.assertEqual([(m["at"],m["numerator"]) for m in d["timeline"]["meter"]],[([0,1],4),([4,1],3),([7,1],4),([11,1],3)])
        self.assertEqual([(m["at"],m["bpm"][0]) for m in d["timeline"]["tempo"]],[([0,1],120),([4,1],60),([7,1],120),([11,1],60)])

    @staticmethod
    def words(text):
        return f'<direction><direction-type><words>{text}</words></direction-type></direction>'

    def test_da_capo_dal_segno_and_coda(self):
        b=self.bar;f=self.FORWARD;r=self.BACKWARD;e=self.ending;w=self.words
        fine=w("Fine")
        cases=[# Repeats are not taken on the return.
               ("AABCCABC",(b("A")+r,b("B"),f+b("C")+'<sound dacapo="yes"/>'+r)),
               ("ABCDAB",(b("A"),b("B")+'<sound fine="yes"/>',b("C"),b("D")+w("D.C. al Fine"))),
               ("ABCDBC",(b("A"),'<sound segno="segno"/>'+b("B"),b("C")+fine,b("D")+'<sound dalsegno="segno"/>')),
               ("ABCDABE",(b("A"),b("B")+w("To Coda"),b("C"),b("D")+w("D.C. al Coda"),w("Coda")+b("E"))),
               # A first ending is skipped on the return and the last one played.
               ("ABACDAC",(f+b("A"),e("1",b("B"),True),e("2",b("C")+fine),b("D")+w("Da Capo al Fine"))),
               # Printed words may stand a bar early.
               ("ABCDA",(b("A"),w("Trio")+b("B"),b("C")+w("Menuetto D.C."),b("D"))),
               ("AABBCCDDAB",(b("A")+r,f+b("B")+r,f+b("C")+r,f+b("D")+w("M.D.C.")+r))]
        for want,measures in cases:
            with self.subTest(want=want):
                self.assertEqual(self.played(*measures),want)
                self.assertIn("jump-expanded",[n["code"] for n in self.parse(measures)[1].notices])

    def test_unclear_jumps_need_a_given_order(self):
        b=self.bar;w=self.words
        cases=[(b("A"),b("B")+w("D.C. al Fine")),(b("A"),b("B")+w("D.S. al Fine")),(b("A"),b("B")+w("D.C.")),
               (b("A")+w("Fine"),b("B")+w("Fine"),b("C")+w("D.C. al Fine")),
               (b("A"),b("B")+'<sound dacapo="yes"/>',b("C")),
               (b("A"),b("B")+w("Da capo, but only if the singer is ready"))]
        for measures in cases:
            with self.subTest(measures=measures):
                with self.assertRaises(ConversionError):self.parse(measures)
        data=self.source(cases[-1])
        d,r=import_musicxml(data,play="1-2, 1")
        self.assertEqual([e["pitch"]["step"] for e in d["events"]],["A","B","A"])
        self.assertIn("play-order-given",[n["code"] for n in r.notices])
        for bad in ("","0-1","2-1","1-3","x","1,,2"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ConversionError,"--play"):import_musicxml(data,play=bad)

    def test_first_ending_without_a_start(self):
        b=self.bar;f=self.FORWARD
        lost='<barline location="right"><ending number="" type="stop"/><repeat direction="backward"/></barline>'
        d,r=self.parse((f+b("A"),b("B")+lost,self.ending("2",b("C")),b("D")))
        self.assertEqual("".join(e["pitch"]["step"] for e in d["events"]),"ABACD")
        self.assertIn("ending-start-inferred",[n["code"] for n in r.notices])

    def test_parts_with_different_meters_or_tempos(self):
        meter=lambda n:f'<attributes><time><beats>{n}</beats><beat-type>4</beat-type></time></attributes>'
        d,r=self.parse((meter(4)+'<sound tempo="60"/>'+self.bar("A"),self.bar("A")),(meter(2)+'<sound tempo="70"/>'+self.bar("C"),self.bar("C")))
        self.assertEqual(d["timeline"]["meter"],[dict(at=[0,1],numerator=4,denominator=4)])
        self.assertEqual(d["timeline"]["tempo"][0]["bpm"],[60,1])
        self.assertLessEqual({"meter-conflict","tempo-conflict"},{n["code"] for n in r.notices})

    def test_tie_across_jump(self):
        start='<tie type="start"/>';stop='<tie type="stop"/>'
        d,r=self.parse((self.bar("A"),self.bar("B",start)+self.BACKWARD,self.bar("B",stop)))
        self.assertEqual([(e["pitch"]["step"],e["at"],e["duration"]) for e in d["events"]],
                         [("A",[0,1],[4,1]),("B",[4,1],[4,1]),("A",[8,1],[4,1]),("B",[12,1],[8,1])])
        self.assertIn("tie-ended-at-jump",[n["code"] for n in r.notices])

    def grace(self,step,chord=False,slash=False,tie=False):
        return ('<note><grace'+(' slash="yes"' if slash else '')+'/>'+('<chord/>' if chord else '')+
                f'<pitch><step>{step}</step><octave>5</octave></pitch>'+('<tie type="start"/>' if tie else '')+'<type>eighth</type></note>')

    def test_grace_notes_round_trip_without_core_time(self):
        d,r=self.parse((self.grace("D",slash=True)+self.grace("E")+self.grace("G",chord=True)+self.bar("C"),self.bar("D")))
        self.assertEqual([e["at"] for e in d["events"]],[[0,1],[4,1]])
        p=lambda s:dict(step=s,octave=5)
        groups=[dict(before="e1",voice="p1:v1",at=[0,1],notes=[
            dict(pitches=[p("D")],slash=True,type="eighth"),dict(pitches=[p("E"),p("G")],type="eighth")])]
        self.assertEqual(d["extensions"]["omc.grace/0.1"]["groups"],groups)
        self.assertIn("grace-extension",[n["code"] for n in r.notices])
        again,_=import_musicxml(export_musicxml(d)[0])
        self.assertEqual(signature(again),signature(d))
        self.assertEqual(again["extensions"]["omc.grace/0.1"]["groups"],groups)
        _,midi=export_midi(d)
        self.assertIn("extension-not-exported",[n["code"] for n in midi.notices])

    def test_grace_edge_cases(self):
        same='<note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><tie type="stop"/></note>'
        d,r=self.parse((self.grace("D",tie=True)+same,))
        self.assertEqual(d["events"][0]["duration"],[4,1])
        self.assertIn("grace-tie",[n["code"] for n in r.notices])
        d,_=self.parse((self.bar("C")+self.grace("D"),))
        self.assertNotIn("before",d["extensions"]["omc.grace/0.1"]["groups"][0])
        self.assertIn("grace-not-exported",[n["code"] for n in export_musicxml(d)[1].notices])
        d,_=self.parse((self.grace("D")+self.bar("C"),))
        for bad in ({"before":"missing"},{"notes":[]},{"notes":[{"pitches":[{"step":"H","octave":4}]}]}):
            broken=copy.deepcopy(d);broken["extensions"]["omc.grace/0.1"]["groups"][0].update(bad)
            with self.subTest(bad=bad):
                with self.assertRaises(ConversionError):export_musicxml(broken)

    def test_cue_notes_keep_time_but_do_not_sound(self):
        cue='<note><cue/><pitch><step>G</step><octave>5</octave></pitch><duration>4</duration></note>'
        d,r=self.parse((cue,self.bar("C")))
        self.assertEqual([(e["pitch"]["step"],e["at"]) for e in d["events"]],[("C",[4,1])])
        self.assertTrue(any("cue note" in n["detail"] for n in r.notices))


class RealScoreFeatures(unittest.TestCase):
    """Things found in ordinary scores: transposition, pickups, marks, .mxl files."""
    HEAD='<attributes><divisions>1</divisions>'

    @staticmethod
    def n(step,duration=1,octave=4,extra="",alter=""):
        return (f'<note><pitch><step>{step}</step>'+(f'<alter>{alter}</alter>' if alter else '')+
                f'<octave>{octave}</octave></pitch><duration>{duration}</duration>{extra}</note>')

    def one(self,*measures,front=""):
        body="".join(f'<measure number="{i}">{m}</measure>' for i,m in enumerate(measures,1))
        return ('<score-partwise version="4.0">'+front+'<part-list><score-part id="P1"><part-name>X</part-name></score-part></part-list>'
                '<part id="P1">'+body+'</part></score-partwise>').encode()

    def test_transposing_parts_become_concert_pitch(self):
        def sounding(transpose,written,fifths=0):
            d,r=import_musicxml(self.one(self.HEAD+f'<key><fifths>{fifths}</fifths></key><transpose>{transpose}</transpose></attributes>'+written))
            self.assertIn("transposed",[n["code"] for n in r.notices])
            p=d["events"][0]["pitch"]
            return p["step"],p.get("alter",[0,1])[0],p["octave"],d["timeline"]["key_signature"][0]["fifths"]
        # Clarinet in B flat: written C sounds B flat, written D major is concert C.
        self.assertEqual(sounding("<diatonic>-1</diatonic><chromatic>-2</chromatic>",self.n("C"),2),("B",-1,3,0))
        # Horn in F and clarinet in A, the latter without a diatonic hint.
        self.assertEqual(sounding("<diatonic>-4</diatonic><chromatic>-7</chromatic>",self.n("F",alter="1"),1),("B",0,3,0))
        self.assertEqual(sounding("<chromatic>-3</chromatic>",self.n("C"),0),("A",0,3,3))
        # Double bass sounds an octave lower; key unchanged.
        self.assertEqual(sounding("<chromatic>0</chromatic><octave-change>-1</octave-change>",self.n("E"),-2),("E",0,3,-2))

    def test_pickup_keeps_later_bars_in_place(self):
        d,_=import_musicxml(self.one(self.HEAD+'</attributes>'+self.n("G"),self.n("C",4),self.n("D",4)))
        self.assertEqual([m["at"] for m in d["timeline"]["meter"]],[[0,1],[1,1]])
        xml,_=export_musicxml(d);root=ET.fromstring(xml)
        self.assertEqual([m.get("implicit") for m in root.iter("measure")],["yes",None,None])
        self.assertEqual(import_musicxml(xml)[0]["timeline"],d["timeline"])

    def test_unmatched_ties_keep_the_notes(self):
        d,r=import_musicxml(self.one(self.HEAD+'</attributes>'+self.n("C",2,extra='<tie type="stop"/>')+self.n("D",2,extra='<tie type="start"/>')))
        self.assertEqual([e["duration"] for e in d["events"]],[[2,1],[2,1]])
        self.assertIn("tie-unresolved",[n["code"] for n in r.notices])

    def test_marks_metadata_and_compressed_file_round_trip(self):
        front=('<work><work-title>آواز</work-title></work><identification><creator type="composer">A. B.</creator><rights>CC0</rights></identification>')
        mark=lambda inner:f'<notations>{inner}</notations>'
        data=self.one(self.HEAD+'</attributes><direction><direction-type><dynamics><mf/></dynamics></direction-type><offset>1</offset></direction>'
            +self.n("C",extra=mark('<slur type="start" number="1"/><articulations><staccato/><accent/></articulations>')+'<lyric number="1"><syllabic>begin</syllabic><text>آ</text></lyric>')
            +self.n("D",extra=mark('<slur type="stop" number="1"/><slur type="start" number="2"/>'))
            +self.n("E",2,extra=mark('<slur type="stop" number="2"/><fermata/>')),front=front)
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w") as z:
            z.writestr("META-INF/container.xml",'<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>')
            z.writestr("score.xml",data)
        d,_=import_musicxml(buffer.getvalue())
        self.assertEqual(extension_errors(d),[])
        self.assertEqual(d["metadata"],dict(title="آواز",creators=[dict(name="A. B.",role="composer")],rights="CC0"))
        marks=d["extensions"]["omc.notation/0.1"]
        self.assertEqual(marks,{"events":{"e1":{"articulations":["staccato","accent"],"lyrics":[dict(verse="1",text="آ",syllabic="begin")]},"e3":{"fermata":True}},
                                "slurs":[{"from":"e1","to":"e2"},{"from":"e2","to":"e3"}],"dynamics":[dict(at=[1,1],mark="mf")]})
        again,_=import_musicxml(export_musicxml(d)[0])
        self.assertEqual((again["metadata"],again["extensions"],signature(again)),(d["metadata"],d["extensions"],signature(d)))

    def test_piano_voices_share_one_part(self):
        d,_=import_musicxml(self.one(self.HEAD+'</attributes>'+self.n("C",4,extra="<voice>1</voice>")+'<backup><duration>4</duration></backup>'+self.n("E",4,3,"<voice>5</voice>")))
        self.assertEqual([v["part"] for v in d["voices"]],["p1","p1"])
        root=ET.fromstring(export_musicxml(d)[0])
        self.assertEqual(len(root.findall("part")),1)
        self.assertEqual(sorted(n.findtext("voice") for n in root.iter("note")),["1","2"])

    def test_bad_extension_stops_export(self):
        d,_=import_musicxml(self.one(self.HEAD+'</attributes>'+self.n("C",4)))
        d["extensions"]={"omc.notation/0.1":{"slurs":[{"from":"e1","to":"nope"}]}}
        with self.assertRaisesRegex(ConversionError,"Extension validation"):export_musicxml(d)


class ExactNumberInterchange(unittest.TestCase):
    def test_integral_decimal_input(self):
        d=score([note(octave=Decimal("4.0"))])
        d["timeline"]["meter"][0].update(numerator=Decimal("4.0"),denominator=Decimal("4.0"))
        d["timeline"]["key_signature"]=[dict(at=[0,1],fifths=Decimal("-2.0"),mode="minor")]
        self.assertEqual(validate_document(d),[])
        m,_=import_midi(export_midi(d)[0])
        x,_=import_musicxml(export_musicxml(d)[0])
        self.assertEqual(signature(m,True),signature(d,True))
        self.assertEqual(signature(x),signature(d))
        self.assertEqual(x["timeline"],d["timeline"])
        self.assertEqual(m["timeline"],d["timeline"])

    def test_sound_offset_overrides_direction_offset(self):
        d,_=import_musicxml(xml_score('<attributes><divisions>4</divisions></attributes>'
          '<direction><direction-type><words>Tempo</words></direction-type>'
          '<offset sound="yes">1</offset><sound tempo="60"><offset>3</offset></sound></direction>'
          +note_xml('<pitch><step>C</step><octave>4</octave></pitch>')))
        self.assertEqual(d["timeline"]["tempo"][1]["at"],[3,4])


class CLIInterchange(unittest.TestCase):
    def run_cli(self,*args):
        return subprocess.run([sys.executable,str(ROOT/"omc_convert.py"),*map(str,args)],capture_output=True,text=True)

    def test_all_four_directions_and_report(self):
        with tempfile.TemporaryDirectory() as temp:
            t=Path(temp);source=ROOT/"examples/example-phrase-0.4.omc.json"
            for name,ext in [("midi","mid"),("musicxml","musicxml")]:
                file=t/("score."+ext);output=t/(name+".omc.json")
                r=self.run_cli(name+"-export",source,file)
                self.assertEqual(r.returncode,0,r.stderr)
                report=json.loads((t/(file.name+".loss.json")).read_text())
                self.assertEqual(report["profile"],"omc-interchange/0.4")
                self.assertTrue(report["notices"])
                r=self.run_cli(name+"-import",file,output)
                self.assertEqual(r.returncode,0,r.stderr)
                self.assertEqual(validate_document(load_document(output)),[])
                self.assertTrue((t/(output.name+".loss.json")).is_file())

    def test_refuse_overwrite_and_failed_convert(self):
        with tempfile.TemporaryDirectory() as temp:
            t=Path(temp);source=t/"bad.json";source.write_text("not json")
            output=t/"test.mid"
            r=self.run_cli("midi-export",source,output)
            self.assertEqual(r.returncode,1);self.assertFalse(output.exists())
            output.write_bytes(b"original")
            r=self.run_cli("midi-export",source,output)
            self.assertEqual(r.returncode,1);self.assertIn("overwrite",r.stderr)
            self.assertEqual(output.read_bytes(),b"original")


if __name__=="__main__":
    unittest.main()
