"""SMF 0/1 PPQ import and SMF 1 export; exact event timing, explicit losses."""
from collections import Counter
from fractions import Fraction
import re
import struct

from omc_perform import Loudness, registry
from omc_validate import extension_errors
from .common import (ConversionError, Report, baseline_losses, exact_grid, frac,
                     kind, make_document, pair, require_valid, staff_reduction,
                     ticks, times, voice_groups)

STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SPELLINGS = [("C", 0), ("C", 1), ("D", 0), ("D", 1), ("E", 0), ("F", 0),
             ("F", 1), ("G", 0), ("G", 1), ("A", 0), ("A", 1), ("B", 0)]
MIDI_EXTENSION = "omc.midi/0.1"


def pitch_number(pitch):
    value = 12 * (int(pitch["octave"]) + 1) + STEPS[pitch["step"]] + frac(pitch.get("alter", [0, 1]))
    if value.denominator != 1 or not 0 <= value <= 127:
        raise ConversionError(f"MIDI 1.0 note-number profile cannot encode pitch {pitch}; no pitch rounding.")
    return int(value)


def spelling(number):
    step, alter = SPELLINGS[number % 12]
    p = dict(step=step, octave=number // 12 - 1)
    if alter:
        p["alter"] = [alter, 1]
    return p


def vlq(number):
    if not 0 <= number <= 0x0fffffff:
        raise ConversionError("SMF variable-length delta exceeds 28 bits")
    values = [number & 127]
    number >>= 7
    while number:
        values.append((number & 127) | 128)
        number >>= 7
    return bytes(reversed(values))


def meta(code, payload):
    return bytes([0xff, code]) + vlq(len(payload)) + payload


def track(messages, end=0):
    previous = 0
    out = bytearray()
    for at, priority, data in sorted(messages, key=lambda m: (m[0], m[1], m[2])):
        out += vlq(at - previous) + data
        previous = at
    out += vlq(max(0, end - previous)) + b"\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(out)) + out


def signed_byte(x):
    return int(x) & 0xff


def export_midi(doc):
    require_valid(doc)
    report = Report("omc", "midi-smf1-ppq")
    if "metadata" in doc:
        report.add("metadata", "Title, creators, rights and source are not exported.", "/metadata")
    baseline_losses(doc, report, "SMF", (MIDI_EXTENSION, "omc.instruments/0.1", "omc.notation/0.1"))
    doc = staff_reduction(doc, report, powers_of_two=True)
    players = doc.get("extensions", {}).get("omc.instruments/0.1", {}).get("voices", {})
    notation = doc.get("extensions", {}).get("omc.notation/0.1", {})
    if players or notation:
        problems = [e for e in extension_errors(doc) if e.startswith(("/extensions/omc.instruments~", "/extensions/omc.notation~"))]
        if problems:
            raise ConversionError("Extension validation failed: " + "; ".join(problems[:5]))
    if notation:
        report.add("notation", "Dynamic marks set velocities. Articulation, fermatas, slurs and lyrics are not exported.")
    catalogue = registry()["instruments"] if players else {}
    grid = exact_grid(times(doc), 32767, 480)
    conductor = []
    for m in doc["timeline"]["meter"]:
        num, den = int(m["numerator"]), int(m["denominator"])
        if num > 255 or den & (den - 1) or den.bit_length() > 256:
            raise ConversionError("SMF meter requires numerator 1..255 and a power-of-two denominator")
        conductor.append((ticks(frac(m["at"]), grid), 0, meta(0x58, bytes([num, den.bit_length()-1, 24, 8]))))
    for m in doc["timeline"]["tempo"]:
        qpm = frac(m["bpm"]) * frac(m["beat"])
        exact = Fraction(60_000_000, 1) / qpm
        us = round(exact)
        if not 1 <= us <= 0xffffff:
            raise ConversionError("Tempo is outside SMF 24-bit microseconds/quarter range")
        if us != exact:
            report.add("tempo-quantisation", f"{exact} microseconds/quarter rounded to {us}; event tick times remain exact.", "/timeline/tempo")
        if frac(m["beat"]) != 1:
            report.add("tempo-beat-normalised", "Tempo expressed as quarter notes per minute.", "/timeline/tempo", "normalisation")
        conductor.append((ticks(frac(m["at"]), grid), 1, meta(0x51, us.to_bytes(3, "big"))))
    keys = doc["timeline"].get("key_signature", [])
    if any("voices" in m for m in keys):
        # SMF key signatures belong to the whole file.
        report.add("key-scope", "Key signatures that differ between voices are not exported.", "/timeline/key_signature")
        keys = [m for m in keys if "voices" not in m]
    for m in keys:
        mode = {"ionian": "major", "aeolian": "minor"}.get(m.get("mode"), m.get("mode", "major"))
        if mode not in ("major", "minor"):
            report.add("key-mode-lost", f"SMF has no {mode} mode; wrote major with the same signature.", "/timeline/key_signature")
            mode = "major"
        if "mode" not in m:
            report.add("key-mode-default", "SMF requires major/minor; chose major for unspecified mode.", "/timeline/key_signature", "inference")
        conductor.append((ticks(frac(m["at"]), grid), 2, meta(0x59, bytes([signed_byte(m["fifths"]), int(mode == "minor")]))))
    end = ticks(frac(doc["timeline"]["end"]), grid) if "end" in doc["timeline"] else 0
    output_tracks = [track(conductor, end)]
    channels = iter(c for c in range(16) if c != 9)
    performance = doc.get("extensions", {}).get(MIDI_EXTENSION, {}).get("events", {})
    if not isinstance(performance, dict):
        raise ConversionError("omc.midi/0.1 events must be an object")
    extra_midi = set(doc.get("extensions", {}).get(MIDI_EXTENSION, {})) - {"events"}
    if extra_midi:
        report.add("midi-extension-fields", "Unrecognised MIDI extension fields not exported: " + ", ".join(sorted(extra_midi)), "/extensions/" + MIDI_EXTENSION)
    used_drum_spans = {}
    used_perf = set()
    default_vel = 0
    for voice, events in voice_groups(doc).items():
        for percussion in (False, True):
            notes = [e for e in events if kind(e) == ("unpitched" if percussion else "note")]
            if not notes:
                continue
            channel = 9 if percussion else next(channels, None)
            if channel is None:
                raise ConversionError("SMF profile allows at most 15 pitched voice groups")
            messages = [(0, -1, meta(0x03, (voice or "unspecified").encode("utf-8")))]
            if voice in players and not percussion:
                program = catalogue.get(players[voice]["instrument"], {}).get("midi_program")
                if program is None:
                    report.add("instrument-without-program", f"General MIDI has no close sound for {players[voice]['instrument']}; none was chosen.", "/voices/" + voice)
                else:
                    messages.append((0, -1, bytes([0xc0 | channel, program])))
            loudness = Loudness(doc, voice) if notation.get("dynamics") else None
            occupied = used_drum_spans if percussion else {}
            for e in notes:
                if percussion:
                    match = re.fullmatch(r"midi-percussion:([0-9]{1,3})", e["unpitched"]["sound"])
                    if not match or int(match[1]) > 127:
                        raise ConversionError("MIDI percussion requires unpitched.sound='midi-percussion:0..127'; no instrument guessed.")
                    number = int(match[1])
                else:
                    number = pitch_number(e["pitch"])
                    canonical = spelling(number)
                    if (e["pitch"]["step"], e["pitch"]["octave"], frac(e["pitch"].get("alter", [0,1]))) != (canonical["step"], canonical["octave"], frac(canonical.get("alter", [0,1]))):
                        report.add("enharmonic-spelling", "MIDI stores note number, not enharmonic spelling.", "/events/" + e["id"] + "/pitch")
                start = ticks(frac(e["at"]), grid); end = start + ticks(frac(e["duration"]), grid)
                spans = occupied.setdefault(number, [])
                if any(start < b and a < end for a, b in spans):
                    raise ConversionError(f"Overlapping equal notes on MIDI channel {channel+1} are ambiguous")
                spans.append((start, end))
                velocity = 80
                if e["id"] in performance:
                    data = performance[e["id"]]
                    if not isinstance(data, dict) or not isinstance(data.get("velocity"), int) or isinstance(data.get("velocity"), bool) or not 1 <= data["velocity"] <= 127:
                        raise ConversionError("MIDI extension velocity must be integer 1..127")
                    velocity = data["velocity"]; used_perf.add(e["id"])
                    if set(data) - {"velocity"}:
                        report.add("midi-event-fields", "Unrecognised MIDI event fields not exported.", "/events/" + e["id"])
                elif loudness:
                    velocity = max(1, min(127, round(loudness.attack(frac(e["at"])))))
                else:
                    default_vel += 1
                messages += [(start, 1, bytes([0x90|channel, number, velocity])),
                             (end, 0, bytes([0x80|channel, number, 0]))]
            output_tracks.append(track(messages))
        rests = [e for e in events if kind(e) == "rest"]
        for e in rests:
            report.add("rest-not-explicit", "MIDI retains silence between note events, not explicit rest identity or trailing rest duration.", "/events/" + e["id"])
        if not any(kind(e) != "rest" for e in events):
            report.add("empty-voice", "Voice has no sounding events and is not exported as a track.", "/voices/" + (voice or "unspecified"))
    if default_vel:
        report.add("default-velocity", f"Velocity 80 used for {default_vel} notes without a MIDI velocity extension.", category="inference")
    for key in sorted(set(performance) - used_perf):
        report.add("unused-midi-event", "MIDI event metadata was not exported.", "/extensions/" + MIDI_EXTENSION + "/events/" + key)
    report.add("instrument-playback", "No tuning or performance controls written, and no program beyond those named; MIDI note-number pitches only.", category="inference")
    if len(output_tracks)>65535:
        raise ConversionError("SMF track-count field exceeds 16 bits")
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(output_tracks), grid)
    return header + b"".join(output_tracks), report


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, n):
        if n < 0 or self.pos + n > len(self.data):
            raise ConversionError("Truncated SMF chunk/event")
        b = self.data[self.pos:self.pos+n]
        self.pos += n
        return b

    def byte(self):
        return self.read(1)[0]

    def vlq(self):
        v = 0
        for _ in range(4):
            b = self.byte(); v = (v << 7) | (b & 127)
            if not b & 128:
                return v
        raise ConversionError("Invalid SMF variable-length quantity")

    def done(self):
        return self.pos == len(self.data)


# Pedals prolong or soften the sound; written key presses stay exact without them.
PEDALS = {64: "sustain", 66: "sostenuto", 67: "soft", 69: "hold 2"}


def import_midi(data, identifier="imported-midi"):
    report = Report("midi-smf0/1-ppq", "omc/0.6")

    def put(markers, when, fields, label):
        if markers.get(when, fields) != fields:
            report.add("marker-replaced", f"Two {label} events at quarter-note {when}; the later one in the file is used.", "/timeline", "inference")
        markers[when] = fields
    reader = Reader(data)
    if reader.read(4) != b"MThd":
        raise ConversionError("Not a Standard MIDI File")
    length = int.from_bytes(reader.read(4), "big")
    if length < 6:
        raise ConversionError("Invalid SMF header size")
    fmt, num_tracks, grid = struct.unpack(">HHH", reader.read(6))
    reader.read(length - 6)
    if fmt not in (0, 1) or not num_tracks or (fmt == 0 and num_tracks != 1):
        raise ConversionError("Only SMF format 0 and 1 are supported")
    if not 1 <= grid <= 32767:
        raise ConversionError("SMPTE/invalid division is unsupported; PPQ required")
    meter, tempo, key = {}, {}, {}
    events, voices, velocities = [], {}, {}
    discarded = Counter()
    span_by_channel = {}
    file_end = Fraction(0)
    for ti in range(num_tracks):
        if reader.read(4) != b"MTrk":
            raise ConversionError("Expected SMF MTrk chunk")
        r = Reader(reader.read(int.from_bytes(reader.read(4), "big")))
        at = 0; running = None; active = {}; ended = False
        while not r.done():
            at += r.vlq()
            status = r.byte()
            first = None
            if status < 128:
                if running is None:
                    raise ConversionError("SMF running status has no preceding channel message")
                first, status = status, running
            if status == 0xff:
                running = None
                code = r.byte(); payload = r.read(r.vlq()); when = Fraction(at, grid)
                if code == 0x2f:
                    if payload or not r.done():
                        raise ConversionError("End-of-track must be last and empty")
                    ended = True; break
                if code == 0x51:
                    if len(payload) != 3 or not int.from_bytes(payload, "big"):
                        raise ConversionError("Invalid tempo meta event")
                    put(tempo, when, dict(bpm=pair(Fraction(60_000_000, int.from_bytes(payload, "big"))), beat=[1,1]), "tempo")
                elif code == 0x58:
                    if len(payload) != 4 or not payload[0]:
                        raise ConversionError("Invalid meter meta event")
                    put(meter, when, dict(numerator=payload[0], denominator=1 << payload[1]), "meter")
                    if payload[2:] != bytes([24,8]):
                        discarded["metronome-click/notation parameters"] += 1
                elif code == 0x59:
                    if len(payload) != 2 or payload[1] not in (0,1):
                        raise ConversionError("Invalid key meta event")
                    fifths = int.from_bytes(payload[:1], "big", signed=True)
                    if not -7 <= fifths <= 7:
                        raise ConversionError("Invalid key signature")
                    put(key, when, dict(fifths=fifths, mode="minor" if payload[1] else "major"), "key signature")
                else:
                    discarded[f"meta 0x{code:02x}"] += 1
                continue
            if status in (0xf0, 0xf7):
                running = None; r.read(r.vlq()); discarded["SysEx"] += 1; continue
            if not 0x80 <= status < 0xf0:
                raise ConversionError(f"Unsupported SMF status 0x{status:02x}")
            running = status
            op, ch = status >> 4, status & 15
            a = first if first is not None else r.byte()
            b = r.byte() if op not in (0xc,0xd) else None
            if a >= 128 or (b is not None and b >= 128):
                raise ConversionError("Invalid SMF channel data")
            if op == 9 and b:
                if (ch,a) in active:
                    raise ConversionError("Overlapping equal notes in a MIDI track/channel are ambiguous")
                active[ch,a] = (at,b)
            elif op == 8 or (op == 9 and b == 0):
                if (ch,a) not in active:
                    raise ConversionError("MIDI note off has no corresponding note on")
                start,velocity = active.pop((ch,a))
                if at <= start:
                    raise ConversionError("Zero-length MIDI note cannot be a positive OMC event")
                spans = span_by_channel.setdefault((ch,a), [])
                if any(start < end2 and start2 < at for start2,end2 in spans):
                    raise ConversionError("Overlapping equal notes across tracks on one MIDI channel are ambiguous")
                spans.append((start,at))
                vid = f"t{ti+1}c{ch+1}"
                voices[vid] = {"id":vid}
                eid = f"e{len(events)+1}"
                event = dict(id=eid, voice=vid, at=pair(Fraction(start,grid)), duration=pair(Fraction(at-start,grid)))
                if ch == 9:
                    event.update(kind="unpitched", unpitched={"sound":f"midi-percussion:{a}"})
                else:
                    event.update(kind="note",pitch=spelling(a))
                events.append(event); velocities[eid] = {"velocity":velocity}
                if op == 8 and b:
                    discarded["release velocity"] += 1
            elif op == 0xe and (a, b) == (0, 64):
                discarded["centred pitch bend"] += 1
            elif op == 0xe:
                raise ConversionError("Pitch bend is outside the discrete-pitch MIDI profile; no silent microtone loss.")
            elif op == 0xb and a in PEDALS:
                discarded[f"{PEDALS[a]} pedal"] += 1
            elif op == 0xb and a in (120, 123, 124, 125, 126, 127) and any(c == ch for c, _ in active):
                # These cut notes that are still held, so written lengths would be wrong.
                raise ConversionError(f"MIDI controller {a} cuts sounding notes; unsupported by this profile")
            else:
                discarded[f"channel message 0x{op:x}"] += 1
        if not ended or active:
            raise ConversionError("MIDI track missing end-of-track or has unclosed notes")
        file_end = max(file_end, Fraction(at, grid))
    if not reader.done():
        raise ConversionError("Unexpected data after SMF tracks")
    if any(name.endswith("pedal") for name in discarded):
        report.add("pedal", "Durations are key presses. With the pedals the sound may last longer.")
    for name,count in sorted(discarded.items()):
        report.add("midi-unmapped", f"{count} {name} message(s) not represented.")
    report.add("midi-spelling", "Note numbers use a deterministic sharp spelling; original written spelling and tuning cannot be inferred.", category="inference")
    report.add("midi-voice", "Voice IDs generated per track/channel; note-on velocities retained in omc.midi/0.1.", category="normalisation")
    report.add("midi-rests", "SMF has gaps, not explicit score rests; none invented.", category="normalisation")
    return make_document(identifier,meter,tempo,key,list(voices.values()),events,report,{MIDI_EXTENSION:{"events":velocities}},file_end), report
