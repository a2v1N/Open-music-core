"""Make a separate written part for each instrument of one score.

  python omc_parts.py FILE FOLDER

FILE is a document (.omc.json) or source code (.omc). FOLDER receives one MusicXML
file for each part. Each is written the way that player reads: a guitar an octave
higher than it sounds, a clarinet in B flat a tone higher, a cello in bass clef. The
sound does not change: reading a part back gives the pitches of the score, and this
is checked before the file is written. Notes an instrument probably cannot play are listed.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from omc_code import compile_source, read_pitch
from omc_interop.common import ConversionError, frac, meters_for, staff_reduction
from omc_interop.musicxml import Report, export_musicxml, import_musicxml, measure_bounds, transpose_fifths, transpose_pitch
from omc_perform import LEVELS, SEMITONES, Clock, Loudness
from omc_validate import ROOT, _rational, extension_errors, load_document, validate_document

TYPES = {Fraction(4): "whole", Fraction(2): "half", Fraction(1): "quarter", Fraction(1, 2): "eighth", Fraction(1, 4): "16th", Fraction(1, 8): "32nd", Fraction(1, 16): "64th"}
ALTERS = {-2: "flat-flat", -1.5: "three-quarters-flat", -1: "flat", -0.5: "quarter-flat", 0: "natural", 0.5: "quarter-sharp", 1: "sharp", 1.5: "three-quarters-sharp", 2: "double-sharp"}
SHARPS = "FCGDAEB"


def conventions():
    return load_document(ROOT / "data/written-parts.json")["instruments"]


def height(pitch):
    return 12 * int(pitch["octave"]) + SEMITONES[pitch["step"]] + float(_rational(pitch.get("alter", [0, 1])))


def name(pitch):
    alter = _rational(pitch.get("alter", [0, 1]))
    return pitch["step"] + {1: "#", -1: "b", 0: "", Fraction(-1, 2): " koron", Fraction(1, 2): " sori"}.get(alter, f"{{{alter}}}") + str(pitch["octave"])


def groups(document):
    """[(name, instrument, [voice ids])], one for each part."""
    players = document.get("extensions", {}).get("omc.instruments/0.1", {}).get("voices", {})
    found = {}
    for voice in document.get("voices", []):
        instrument = players.get(voice["id"], {}).get("instrument", "")
        # Different instruments never share a page, even within one section.
        key = (voice.get("part", voice["id"]), instrument)
        found.setdefault(key, []).append(voice["id"])
    several = [label for label, _ in found]
    return [(label if several.count(label) == 1 else f"{label}-{instrument}", instrument, ids) for (label, instrument), ids in found.items()]


def warnings(document, instrument, ids):
    about = conventions().get(instrument, {})
    notes = [e for e in document["events"] if e.get("voice") in ids and "pitch" in e]
    result = []
    if "range" in about:
        low, high = (height(read_pitch(p, 0)) for p in about["range"])
        outside = [e for e in notes if not low <= height(e["pitch"]) <= high]
        if outside:
            result.append(f"{len(outside)} note(s) outside the usual range {about['range'][0]} to {about['range'][1]}, first {name(outside[0]['pitch'])} in {outside[0]['id']}")
    if about.get("one_tuning_per_note"):
        tuned = {}
        for e in notes:
            tuned.setdefault((e["pitch"]["step"], e["pitch"]["octave"]), {})[_rational(e["pitch"].get("alter", [0, 1]))] = e["pitch"]
        for variants in tuned.values():
            if len(variants) > 1:
                result.append("needs " + " and ".join(name(p) for p in variants.values()) + ", but each note of this instrument is tuned to one pitch before playing")
    return result


def one_part(document, title, ids, shift):
    """The score reduced to some voices, with pitches moved to written pitch."""
    up = (-shift[0], -shift[1])
    ext = document.get("extensions", {})
    # Positions are kept, so silence before an entry and after the last note stays.
    length = max([frac(e["at"]) + frac(e["duration"]) for e in document["events"]] + [frac(document["timeline"].get("end", [0, 1]))])
    events = [dict(e, pitch=transpose_pitch(e["pitch"], up)) if "pitch" in e else e for e in document["events"] if e.get("voice") in ids]
    kept = {e["id"] for e in events}
    notation = ext.get("omc.notation/0.1", {})
    grace = ext.get("omc.grace/0.1", {}).get("groups", [])
    timeline = dict(document["timeline"], end=[length.numerator, length.denominator])
    if "key_signature" in timeline:
        report = Report("", "")
        timeline["key_signature"] = [dict({k: v for k, v in m.items() if k != "voices"}, fifths=transpose_fifths(int(m["fifths"]), up, report),
                                          **({"voices": [v for v in m["voices"] if v in ids]} if "voices" in m else {}))
                                     for m in timeline["key_signature"] if "voices" not in m or set(m["voices"]) & set(ids)]
    extensions = {}
    marks = {"events": {k: v for k, v in notation.get("events", {}).items() if k in kept},
             "slurs": [s for s in notation.get("slurs", []) if {s["from"], s["to"]} <= kept],
             "dynamics": [dict({k: v for k, v in m.items() if k != "voices"}, **({"voices": [v for v in m["voices"] if v in ids]} if "voices" in m else {}))
                          for m in notation.get("dynamics", []) if "voices" not in m or set(m["voices"]) & set(ids)]}
    if any(marks.values()):
        extensions["omc.notation/0.1"] = {k: v for k, v in marks.items() if v}
    mine = [dict(g, notes=[dict(n, pitches=[transpose_pitch(p, up) for p in n["pitches"]]) for n in g["notes"]]) for g in grace if g.get("before") in kept]
    if mine:
        extensions["omc.grace/0.1"] = dict(groups=mine)
    return dict({k: document[k] for k in ("spec", "id", "metadata") if k in document}, timeline=timeline,
                voices=[dict(v, part=title, instrument_hint=title) for v in document["voices"] if v["id"] in ids], events=events, extensions=extensions)


WORDS = {"pizzicato": "pizz.", "col-legno": "col legno", "sul-ponticello": "sul pont.", "sul-tasto": "sul tasto", "natural-harmonic": "harmonic",
         "flutter-tongue": "flutter-tongue", "palm-mute": "P.M.", "no-vibrato": "senza vibrato"}


def directions(document, ids):
    """[(position, tag, attributes, text)]: written instructions between the notes."""
    shaping = document.get("extensions", {}).get("omc.expression/0.1", {})
    result, techniques = [], shaping.get("techniques", {})
    for voice in ids:
        now = ()
        level = Loudness(document, voice)
        for event in sorted((e for e in document["events"] if e.get("voice") == voice and e.get("kind") != "rest"), key=lambda e: _rational(e["at"])):
            wanted = tuple(techniques.get(event["id"], []))
            if wanted != now:
                text = ", ".join(WORDS.get(t, t) for t in wanted) or ("arco" if "pizzicato" in now else "ordinary")
                result.append((_rational(event["at"]), "words", {}, text))
                now = wanted
        for swell in shaping.get("swells", []):
            if voice in swell.get("voices", [voice]):
                start, stop = _rational(swell["from"]), _rational(swell["to"])
                rising = LEVELS[swell["mark"]] >= level.settled(start)
                result += [(start, "wedge", {"type": "crescendo" if rising else "diminuendo"}, None), (stop, "wedge", {"type": "stop"}, None),
                           (stop, "dynamics", {}, swell["mark"])]
        for pedal in shaping.get("pedal", []):
            if voice in pedal["voices"]:
                result += [(_rational(pedal["from"]), "pedal", {"type": "start"}, None), (_rational(pedal["to"]), "pedal", {"type": "stop"}, None)]
    clock = Clock(document)
    for ramp in shaping.get("tempo_ramps", []):
        start, stop = _rational(ramp["from"]), _rational(ramp["to"])
        before = next(p[2] for p in clock.pieces if p[0] == start)
        after = float(_rational(ramp["bpm"]) * _rational(ramp["beat"]))
        result += [(start, "words", {}, "accel." if after > before else "rit."), (stop, "words", {}, f"to {after:g} quarter notes per minute")]
    unique = []
    for item in sorted(result, key=lambda r: r[0]):
        if item not in unique:
            unique.append(item)
    return unique


def finish(xml, shift, clef, bounds, spoken):
    """Add what a reader sees: clef, transposition, note shapes, accidentals and words."""
    root = ET.fromstring(xml)
    part = root.find("part")
    divisions = Fraction(part.findtext("measure/attributes/divisions"))
    end = bounds[-1][1]
    for (start, stop, _), measure in zip(bounds, part.findall("measure")):
        # Silence is hidden in an exchange file, but a player needs to see it.
        voices = {n.findtext("voice") for n in measure.findall("note")}
        for node in measure.findall("note"):
            if node.get("print-object") == "no" and node.findtext("voice") == min(voices):
                node.attrib.clear()
                if Fraction(node.findtext("duration")) / divisions == stop - start:
                    node.find("rest").set("measure", "yes")
        place = next((i for i, c in enumerate(measure) if c.tag in ("note", "backup")), len(measure))
        for at, tag, attributes, text in spoken:
            # What closes a line at the very end belongs to the last bar.
            if start <= at < stop or at == stop == end:
                node = ET.Element("direction", placement="below" if tag in ("wedge", "dynamics", "pedal") else "above")
                child = ET.SubElement(ET.SubElement(node, "direction-type"), tag, attributes)
                if tag == "dynamics":
                    ET.SubElement(child, text)
                elif text:
                    child.text = text
                if at != start:
                    offset = (at - start) * divisions
                    if offset.denominator != 1:
                        continue
                    ET.SubElement(node, "offset").text = str(offset)
                measure.insert(place, node)
                place += 1
    first = part.find("measure/attributes")
    sign = ET.SubElement(first, "clef")
    ET.SubElement(sign, "sign").text = clef[0]
    ET.SubElement(sign, "line").text = clef[1]
    if tuple(shift) != (0, 0):
        octaves = int(shift[0] / 7)
        move = ET.SubElement(first, "transpose")
        ET.SubElement(move, "diatonic").text = str(shift[0] - 7 * octaves)
        ET.SubElement(move, "chromatic").text = str(shift[1] - 12 * octaves)
        if octaves:
            ET.SubElement(move, "octave-change").text = str(octaves)
    fifths = 0
    for measure in part.findall("measure"):
        shown = {}
        for node in measure:
            if node.tag == "attributes" and node.find("key") is not None:
                fifths = int(node.findtext("key/fifths"))
            if node.tag != "note":
                continue
            at = next((i for i, c in enumerate(node) if c.tag == "voice"), len(node) - 1) + 1
            length = Fraction(node.findtext("duration") or 0) / divisions
            if node.find("type") is not None:
                at += 1
            elif node.get("print-object") != "no" and node.find("rest[@measure]") is None:
                for dots in (0, 1, 2):
                    plain = length / (2 - Fraction(1, 2 ** dots))
                    if plain in TYPES:
                        for tag in ["type"] + ["dot"] * dots:
                            child = ET.Element(tag)
                            if tag == "type":
                                child.text = TYPES[plain]
                            node.insert(at, child)
                            at += 1
                        break
            pitch = node.find("pitch")
            if pitch is not None and "stop" not in {t.get("type") for t in node.findall("tie")}:
                step, alter = pitch.findtext("step"), float(pitch.findtext("alter", "0"))
                key = 1 if step in SHARPS[:max(fifths, 0)] else -1 if fifths < 0 and step in SHARPS[fifths:] else 0
                place = (step, pitch.findtext("octave"))
                if shown.get(place, key) != alter and alter in ALTERS:
                    child = ET.Element("accidental")
                    child.text = ALTERS[alter]
                    node.insert(at, child)
                shown[place] = alter
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def make_parts(document):
    """[(part name, MusicXML bytes, warnings)] for every part of a score."""
    errors = validate_document(document) or extension_errors(document)
    if errors:
        raise ValueError("; ".join(errors[:5]))
    result = []
    for title, instrument, ids in groups(document):
        about = conventions().get(instrument, {})
        shift = about.get("written_to_sounding", [0, 0])
        losses, score = Report("omc", "part"), document
        document = staff_reduction(meters_for(score, ids), losses)
        reduced = one_part(document, title, ids, shift)
        xml, _ = export_musicxml(reduced)
        notes = [height(e["pitch"]) for e in document["events"] if e.get("voice") in ids and "pitch" in e]
        clef = about.get("clef") or ("F4" if instrument in ("piano", "harp", "harpsichord", "marimba") and notes and sum(notes) / len(notes) < 48 else "G2")
        page = finish(xml, shift, clef, measure_bounds(reduced, Report("", "")), directions(document, ids))
        # The promise of this tool: whoever plays the page sounds the score.
        sounding = lambda d: sorted((frac(e["at"]), frac(e["duration"]), height(e["pitch"])) for e in d["events"] if "pitch" in e)
        wanted = dict(events=[e for e in document["events"] if e.get("voice") in ids])
        if sounding(import_musicxml(page)[0]) != sounding(wanted):
            raise ConversionError(f"part {title}: the written part would not sound like the score")
        result.append((title, page, warnings(document, instrument, ids) + [n["detail"] for n in losses.notices if n["code"] != "meter-per-voice"]))
        document = score
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        document = load_document(args.file) if args.file.suffix == ".json" else compile_source(args.file.read_text(encoding="utf-8"), args.file.name.split(".")[0])
        parts = make_parts(document)
        args.folder.mkdir(parents=True, exist_ok=True)
        for number, (title, page, notes) in enumerate(parts, 1):
            safe = re.sub(r"[^\w-]+", "-", title)
            path = args.folder / f"{number:02d}-{safe}.musicxml"
            path.write_bytes(page)
            print(path)
            for note in notes:
                print(f"  check: {note}")
        return 0
    except (OSError, ValueError, ArithmeticError, RecursionError) as error:
        print(f"{args.file}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
