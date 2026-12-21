"""Write music as source code, and compile it to an exact Open Music Core document.

  python omc_code.py compile piece.omc piece.omc.json
  python omc_code.py show piece.omc.json              the same music as source code

The language is described in docs/code.md. Every mistake is reported with its line,
and a bar line checks that the bar adds up. The same source always gives the same
document, and so the same performance plan.
"""
from __future__ import annotations

import argparse
from fractions import Fraction as F
import json
from pathlib import Path
import re
import sys

from omc_perform import ATTACKS, LEVELS, registry
from omc_validate import CURRENT, _rational, extension_errors, load_document, validate_document

ALTER = {"": F(0), "#": F(1), "b": F(-1), "##": F(2), "bb": F(-2), "k": F(-1, 2), "s": F(1, 2)}
SIGN = {v: k for k, v in ALTER.items()}
NUMBER = r"[0-9]+(?:/[0-9]+)?"
PITCH = rf"([A-G])(##|bb|#|b|k|s|\{{-?{NUMBER}\}})?(-1|[0-9])"
ARTICULATIONS = ("accent", "strong-accent", "staccato", "staccatissimo", "tenuto", "detached-legato", "spiccato")
TECHNIQUES = ("arco", "pizzicato", "col-legno", "sul-ponticello", "sul-tasto", "natural-harmonic", "tremolo", "flutter-tongue", "trill",
              "mute", "open", "palm-mute", "vibrato", "no-vibrato", "whisper", "falsetto", "riz")
MODES = ("major", "minor", "ionian", "dorian", "phrygian", "lydian", "mixolydian", "aeolian", "locrian")
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\[[^\]]*\][^\s"]*|[^\s"]+')
EVENT = re.compile(rf"(~)?(\[[^\]]*\]|{PITCH}|r|_|\*[A-Za-z0-9-]+|\*\([^)]*\))(?::({NUMBER}))?((?:\.[a-z-]+)*)")
MAX_TOKENS = 200_000


class CodeError(ValueError):
    pass


def pair(q):
    return [q.numerator, q.denominator]


def fail(line, text):
    raise CodeError(f"line {line}: {text}")


def fraction(text, line, positive=True):
    if not re.fullmatch(NUMBER, text) or text.endswith("/0"):
        fail(line, f"expected a number such as 2 or 3/2, found {text!r}")
    value = F(text)
    if positive and value <= 0:
        fail(line, "a length must be more than zero")
    return value


def read_pitch(text, line):
    m = re.fullmatch(PITCH, text)
    if not m:
        fail(line, f"{text!r} is not a pitch; write a letter, an accidental and an octave, such as F#4")
    sign = m[2] or ""
    alter = F(sign[1:-1]) if sign.startswith("{") else ALTER[sign]
    return dict(step=m[1], octave=int(m[3]), **({"alter": pair(alter)} if alter else {}))


def unquote(token, line):
    try:
        return json.loads(token)
    except ValueError:
        fail(line, f"bad text {token}")


def compile_source(source, identifier="piece"):
    """Return an OMC document, or raise CodeError with the line of the first mistake."""
    header, blocks, macros, current = [], [], {}, None
    for number, raw in enumerate(source.splitlines(), 1):
        tokens = []
        position = 0
        for m in TOKEN.finditer(raw):
            if raw[position:m.start()].strip():
                fail(number, "unfinished text in quotes")
            position = m.end()
            if m[0].startswith("//"):
                break
            tokens.append((m[0], number))
        else:
            if raw[position:].strip():
                fail(number, "unfinished text in quotes")
        if not tokens:
            continue
        first = tokens[0][0]
        if raw[:1].strip() == "":
            if current is None:
                fail(number, "indented line outside a voice or define block")
            current.extend(tokens)
        elif first.endswith(":") and len(first) > 1 and re.fullmatch(r"[^\s:]+:", first):
            current = []
            blocks.append((first[:-1], number, current))
            current.extend(tokens[1:])
        elif first == "define":
            if len(tokens) < 2 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*:", tokens[1][0]):
                fail(number, "write: define name: notes")
            name = tokens[1][0][:-1]
            if name in macros:
                fail(number, f"{name!r} is defined twice")
            current = macros[name] = []
            current.extend(tokens[2:])
        else:
            current = None
            header.append(tokens)
    return Compiler(identifier, macros).run(header, blocks)


class Compiler:
    def __init__(self, identifier, macros):
        self.macros = macros
        self.document = dict(spec=CURRENT, id=identifier)
        self.metadata, self.meter, self.tempo, self.keys, self.voices, self.events = {}, [], [], [], [], []
        self.instruments, self.tuning, self.offsets, self.ramps = {}, {}, [], []
        self.dynamics, self.swells, self.marks, self.slurs = [], [], {}, []
        self.techniques, self.glides, self.graces, self.counts = {}, [], [], {}
        self.expanded, self.end = 0, None

    def run(self, header, blocks):
        at, version = F(0), False
        for tokens in header:
            words, line = [t for t, _ in tokens], tokens[0][1]
            if not version:
                if words != ["omc", "0.5"]:
                    fail(line, "the first line must be: omc 0.5")
                version = True
                continue
            at = self.header(words, line, at)
        if not version:
            raise CodeError("line 1: the first line must be: omc 0.5")
        self.meter = self.meter or [dict(at=[0, 1], numerator=4, denominator=4)]
        if not self.tempo:
            raise CodeError("no tempo; write for example: tempo 90")
        for name, line, tokens in blocks:
            if name not in {v["id"] for v in self.voices}:
                fail(line, f"voice {name!r} is not declared; write: voice {name} = instrument")
            self.block(name, self.expand(tokens, ()))
        return self.finish()

    def header(self, words, line, at):
        word, rest = words[0], words[1:]
        if word == "at" and len(rest) >= 2:
            return self.header(rest[1:], line, fraction(rest[0], line, False)) and at
        if word in ("title", "rights", "source") and len(rest) == 1 and rest[0].startswith('"'):
            self.metadata[word] = unquote(rest[0], line)
        elif word == "by" and rest and rest[0].startswith('"') and len(rest) <= 2:
            self.metadata.setdefault("creators", []).append(dict(name=unquote(rest[0], line), **({"role": rest[1]} if rest[1:] else {})))
        elif word == "id" and len(rest) == 1:
            self.document["id"] = rest[0]
        elif word == "meter" and len(rest) == 1 and re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", rest[0]):
            n, d = map(int, rest[0].split("/"))
            self.meter.append(dict(at=pair(at), numerator=n, denominator=d))
        elif word == "tempo" and len(rest) in (1, 3) and (len(rest) == 1 or rest[1] == "beat"):
            self.tempo.append(dict(at=pair(at), bpm=pair(fraction(rest[0], line)), beat=pair(fraction(rest[2], line) if rest[1:] else F(1))))
        elif word == "ramp" and len(rest) in (3, 5) and rest[1] == "until" and (len(rest) == 3 or rest[3] == "beat"):
            self.ramps.append({"from": pair(at), "to": pair(fraction(rest[2], line)), "bpm": pair(fraction(rest[0], line)),
                               "beat": pair(fraction(rest[4], line) if rest[3:] else F(1))})
        elif word == "key" and rest and re.fullmatch(r"-?[0-7]", rest[0]):
            marker = dict(at=pair(at), fifths=int(rest[0]))
            more = rest[1:]
            if more and more[0] in MODES:
                marker["mode"] = more.pop(0)
            if more and more[0] == "for" and more[1:]:
                marker["voices"], more = more[1:], []
            if more:
                fail(line, "write: key FIFTHS MODE for VOICE ...")
            self.keys.append(marker)
        elif word == "end" and len(rest) == 1:
            self.end = fraction(rest[0], line)
        elif word == "tuning" and rest[1:2] == ["="] and len(rest) == 3:
            pitch = read_pitch(rest[0], line)
            if "alter" in pitch:
                fail(line, "the reference pitch must be a natural note")
            self.tuning = dict(step=pitch["step"], octave=pitch["octave"], hz=pair(fraction(rest[2], line)))
        elif word == "tune" and len(rest) >= 3 and rest[1] == "=" and re.fullmatch(rf"[+-]?{NUMBER}", rest[2]):
            pitch = read_pitch(rest[0] + "4", line)
            offset = dict(step=pitch["step"], **({"alter": pitch["alter"]} if "alter" in pitch else {}), cents=pair(F(rest[2])))
            if rest[3:4] == ["for"] and rest[4:]:
                offset["voices"] = rest[4:]
            elif rest[3:]:
                fail(line, "write: tune Ak = +10 for VOICE ...")
            self.offsets.append(offset)
        elif word == "voice" and len(rest) >= 3 and rest[1] == "=":
            self.voice(rest, line)
        else:
            fail(line, f"cannot read {' '.join(words)!r}")
        return at

    def voice(self, rest, line):
        name, instrument, more = rest[0], rest[2], rest[3:]
        if any(v["id"] == name for v in self.voices):
            fail(line, f"voice {name!r} is declared twice")
        voice, entry = dict(id=name), {}
        if instrument.startswith('"'):
            entry = dict(instrument="other", description=unquote(instrument, line))
        elif instrument == "percussion":
            entry = None
        elif instrument in registry()["instruments"]:
            entry = dict(instrument=instrument)
        else:
            fail(line, f"unknown instrument {instrument!r}; use a name from instruments.json, percussion, or a description in quotes")
        while more:
            if more[0] == "part" and more[1:]:
                voice["part"] = unquote(more[1], line) if more[1].startswith('"') else more[1]
            elif more[0] == "role" and more[1:]:
                voice["role"] = unquote(more[1], line) if more[1].startswith('"') else more[1]
            elif more[0] == "players" and more[1:] and more[1].isdigit() and entry:
                entry["players"] = int(more[1])
            else:
                fail(line, f"cannot read {' '.join(more)!r}")
            more = more[2:]
        self.voices.append(voice)
        if entry:
            self.instruments[name] = entry

    def expand(self, tokens, inside):
        """Write out $names and repeat N ( ... )."""
        result, i = [], 0
        while i < len(tokens):
            text, line = tokens[i]
            if text.startswith("$"):
                name = text[1:]
                if name not in self.macros:
                    fail(line, f"{name!r} is not defined")
                if name in inside:
                    fail(line, f"{name!r} uses itself")
                result += self.expand(self.macros[name], inside + (name,))
            elif text == "repeat":
                if i + 2 >= len(tokens) or not re.fullmatch(r"[1-9][0-9]{0,3}", tokens[i + 1][0]) or tokens[i + 2][0] != "{":
                    fail(line, "write: repeat 2 { notes }")
                depth, j = 1, i + 3
                while j < len(tokens) and depth:
                    depth += {"{": 1, "}": -1}.get(tokens[j][0], 0)
                    j += 1
                if depth:
                    fail(line, "this repeat has no closing }")
                result += self.expand(tokens[i + 3:j - 1], inside) * int(tokens[i + 1][0])
                i = j - 1
            elif text == "}":
                fail(line, "} without repeat")
            else:
                result.append(tokens[i])
            if len(result) > MAX_TOKENS:
                fail(line, "the music becomes too long when written out")
            i += 1
        return result

    def bar_at(self, position):
        marker = next(m for m in reversed(self.meter) if _rational(m["at"]) <= position)
        length = F(4 * marker["numerator"], marker["denominator"])
        return (position - _rational(marker["at"])) % length, length

    def block(self, voice, tokens):
        at, last, line = F(0), None, 0
        slur, swell, grace, glide, need_slur = None, None, [], None, None
        for text, line in tokens:
            if text == "|":
                inside, length = self.bar_at(at)
                if inside:
                    fail(line, f"{voice}: the bar does not add up; it is {length} quarter notes long and this bar line comes after {inside}")
            elif text.startswith("@"):
                at = fraction(text[1:], line, False)
            elif text.startswith('"'):
                if last is None:
                    fail(line, "a syllable must follow its note")
                self.marks.setdefault(last, {}).setdefault("lyrics", []).append(dict(text=unquote(text, line)))
            elif text.startswith("!"):
                if text[1:] not in LEVELS and text[1:] not in ATTACKS:
                    fail(line, f"{text[1:]!r} is not a dynamic mark")
                self.dynamics.append(dict(at=pair(at), mark=text[1:], voices=[voice]))
            elif text.startswith("<") and text[1:] in LEVELS:
                if swell:
                    fail(line, "a swell is already open")
                swell = (at, text[1:], line)
            elif text == ">":
                if not swell or swell[0] == at:
                    fail(line, "> must close a swell that has some length")
                self.swells.append({"from": pair(swell[0]), "to": pair(at), "mark": swell[1], "voices": [voice]})
                swell = None
            elif text == "(":
                if slur or need_slur:
                    fail(line, "a slur is already open")
                need_slur = line
            elif text == ")":
                if not slur or slur[0] == last:
                    fail(line, ") must close a slur over at least two notes")
                self.slurs.append({"from": slur[0], "to": last})
                slur = None
            elif text == "->":
                if last is None or glide:
                    fail(line, "-> must stand between two notes")
                glide = last
            else:
                m = EVENT.fullmatch(text)
                if not m:
                    fail(line, f"cannot read {text!r}")
                is_grace, what, signs = m[1], m[2], [s for s in m[7].split(".") if s]
                pitches = [read_pitch(p, line) for p in what[1:-1].split()] if what.startswith("[") else [read_pitch(what, line)] if what[0] in "ABCDEFG" else None
                if pitches == []:
                    fail(line, "an empty chord")
                if is_grace:
                    if pitches is None or m[6] or signs:
                        fail(line, "a grace note is ~ and a pitch, with no length")
                    grace.append(dict(pitches=pitches))
                    continue
                if not m[6]:
                    fail(line, f"{text!r} has no length; write for example {what}:1")
                length = fraction(m[6], line)
                if what == "_":
                    if signs:
                        fail(line, "a gap takes no marks")
                    at += length
                    last = None
                    continue
                ids = self.add(voice, at, length, what, pitches, line)
                at += length
                if what == "r":
                    if signs or grace or glide:
                        fail(line, "a rest takes no marks, grace notes or glide")
                    last = None
                    continue
                last = ids[0]
                self.sign(ids, signs, line)
                if grace:
                    self.graces.append(dict(before=last, voice=voice, at=pair(at - length), notes=grace))
                    grace = []
                if glide:
                    if pitches is None:
                        fail(line, "-> needs a pitched note")
                    self.glides.append({"from": glide, "to": last})
                    glide = None
                if need_slur:
                    slur, need_slur = (last, need_slur), None
        for open_, name in ((slur and slur[1] or need_slur, "slur"), (swell and swell[2], "swell")):
            if open_:
                fail(open_, f"this {name} is never closed")
        if grace or glide:
            fail(line, "a grace note or glide with no note after it")

    def add(self, voice, at, length, what, pitches, line):
        items = [dict(kind="note", pitch=p) for p in pitches] if pitches else [dict(kind="rest")] if what == "r" else None
        if items is None:
            sound = what[1:]
            if sound.startswith("("):
                sound = "other: " + sound[1:-1].strip()
            elif sound not in registry()["sounds"]:
                fail(line, f"unknown sound {sound!r}; use a name from instruments.json or *(a description)")
            items = [dict(kind="unpitched", unpitched=dict(sound=sound))]
        ids = []
        for item in items:
            self.counts[voice] = self.counts.get(voice, 0) + 1
            ids.append(f"{voice}{self.counts[voice]}")
            self.events.append(dict(id=ids[-1], voice=voice, kind=item["kind"], at=pair(at), duration=pair(length), **{k: v for k, v in item.items() if k != "kind"}))
        return ids

    def sign(self, ids, signs, line):
        for sign in signs:
            for identifier in ids:
                if sign == "fermata":
                    self.marks.setdefault(identifier, {})["fermata"] = True
                elif sign in ARTICULATIONS:
                    self.marks.setdefault(identifier, {}).setdefault("articulations", []).append(sign)
                elif sign in TECHNIQUES:
                    self.techniques.setdefault(identifier, []).append(sign)
                else:
                    fail(line, f"unknown mark .{sign}")

    def finish(self):
        d = self.document
        order = {v["id"]: i for i, v in enumerate(self.voices)}
        timeline = dict(meter=self.meter, tempo=self.tempo)
        if self.keys:
            timeline["key_signature"] = self.keys
        if self.end:
            timeline["end"] = pair(self.end)
        if self.metadata:
            d["metadata"] = self.metadata
        d.update(timeline=timeline, voices=self.voices, events=sorted(self.events, key=lambda e: (_rational(e["at"]), order[e["voice"]])))
        ext = {}
        if self.instruments:
            ext["omc.instruments/0.1"] = dict(voices=self.instruments)
        if self.tuning or self.offsets:
            ext["omc.tuning/0.1"] = {k: v for k, v in (("reference", self.tuning), ("offsets", self.offsets)) if v}
        notation = {k: v for k, v in (("events", self.marks), ("slurs", self.slurs), ("dynamics", self.dynamics)) if v}
        if notation:
            ext["omc.notation/0.1"] = notation
        shaping = {k: v for k, v in (("swells", self.swells), ("tempo_ramps", self.ramps), ("techniques", self.techniques), ("glides", self.glides)) if v}
        if shaping:
            ext["omc.expression/0.1"] = shaping
        if self.graces:
            ext["omc.grace/0.1"] = dict(groups=self.graces)
        if ext:
            d["extensions"] = ext
        errors = validate_document(d) or extension_errors(d)
        if errors:
            raise CodeError("the music contradicts itself: " + "; ".join(errors[:5]))
        return d


# ---- document to source

def show(document):
    """(source, list of facts the language cannot write)."""
    errors = validate_document(document) or extension_errors(document)
    if errors or document["spec"] != CURRENT:
        raise ValueError("; ".join(errors[:3]) or f"only {CURRENT} documents can be shown; use omc_migrate.py")
    q = lambda v: str(_rational(v))
    text = lambda s: json.dumps(s, ensure_ascii=False)
    word = lambda s: s if re.fullmatch(r"[^\s\"/]+", s) else text(s)
    ext, lost = document.get("extensions", {}), []

    def name(pitch, octave=True):
        alter = _rational(pitch.get("alter", [0, 1]))
        return pitch["step"] + (SIGN[alter] if alter in SIGN else f"{{{alter}}}") + (str(int(pitch["octave"])) if octave else "")

    written = {"omc.instruments/0.1", "omc.tuning/0.1", "omc.notation/0.1", "omc.expression/0.1", "omc.grace/0.1", "omc.provenance/0.1"}
    lost += [f"extension {n}" for n in sorted(ext) if n not in written]
    out = ["omc 0.5", f"id {document['id']}" if re.fullmatch(r"[^\s\"]+", document["id"]) else ""]
    data = document.get("metadata", {})
    for field in ("title", "rights", "source"):
        if field in data:
            out.append(f"{field} {text(data[field])}")
    for person in data.get("creators", []):
        role = person.get("role", "")
        if role and not re.fullmatch(r"[^\s\"]+", role):
            lost.append(f"role {role!r}")
            role = ""
        out.append(f"by {text(person['name'])} {role}".rstrip())
    line, placed = document["timeline"], lambda m: "" if q(m["at"]) == "0" else f"at {q(m['at'])} "
    beat = lambda m: "" if q(m["beat"]) == "1" else f" beat {q(m['beat'])}"
    names = {}
    for i, voice in enumerate(document.get("voices", []), 1):
        names[voice["id"]] = voice["id"] if re.fullmatch(r"[^\s\":/$@!<>()\[\]{}|~*.]+", voice["id"]) and voice["id"] != "define" else f"v{i}"
    scope = lambda item: (" for " + " ".join(names[v] for v in item["voices"])) if "voices" in item else ""
    out += [f"{placed(m)}meter {int(m['numerator'])}/{int(m['denominator'])}" for m in line["meter"]]
    out += [f"{placed(m)}tempo {q(m['bpm'])}{beat(m)}" for m in line["tempo"]]
    shaping = ext.get("omc.expression/0.1", {})
    out += [f"at {q(r['from'])} ramp {q(r['bpm'])} until {q(r['to'])}{beat(r)}" for r in shaping.get("tempo_ramps", [])]
    out += [f"{placed(m)}key {int(m['fifths'])}{' ' + m['mode'] if 'mode' in m else ''}{scope(m)}" for m in line.get("key_signature", [])]
    if "end" in line:
        out.append(f"end {q(line['end'])}")
    tuning = ext.get("omc.tuning/0.1", {})
    if "reference" in tuning:
        out.append(f"tuning {tuning['reference']['step']}{int(tuning['reference']['octave'])} = {q(tuning['reference']['hz'])}")
    out += [f"tune {name(o, False)} = {q(o['cents'])}{scope(o)}" for o in tuning.get("offsets", [])]
    if "name" in tuning:
        lost.append("the name of the tuning")
    if "pedal" in shaping:
        lost.append("pedal")
    out.append("")
    players = ext.get("omc.instruments/0.1", {}).get("voices", {})
    pitched = {e.get("voice") for e in document["events"] if "pitch" in e}
    for voice in document.get("voices", []):
        entry = players.get(voice["id"], {})
        instrument = text(entry["description"]) if entry.get("instrument") == "other" else entry.get("instrument")
        if not instrument:
            if voice["id"] in pitched:
                lost.append(f"voice {voice['id']} has no instrument; written as 'unknown instrument'")
            instrument = '"unknown instrument"' if voice["id"] in pitched else "percussion"
        out.append(f"voice {names[voice['id']]} = {instrument}" + "".join(f" {k} {word(voice[k])}" for k in ("part", "role") if k in voice) +
                   (f" players {int(entry['players'])}" if "players" in entry else ""))
        if "instrument_hint" in voice and voice["id"] not in players:
            lost.append(f"instrument hint {voice['instrument_hint']!r}")
    notation = ext.get("omc.notation/0.1", {})
    marks, techniques = notation.get("events", {}), shaping.get("techniques", {})
    starts, stops = {s["from"]: s["to"] for s in notation.get("slurs", [])}, {s["to"] for s in notation.get("slurs", [])}
    glides = {g["from"]: g["to"] for g in shaping.get("glides", [])}
    graces = {g["before"]: g["notes"] for g in ext.get("omc.grace/0.1", {}).get("groups", []) if "before" in g}
    done = dict(slurs=0, glides=0)
    if any("voice" not in e for e in document["events"]):
        raise ValueError("every event needs a voice to be shown as code")
    meters = [(_rational(m["at"]), F(4 * int(m["numerator"]), int(m["denominator"]))) for m in line["meter"]]

    def bars(start, stop):
        """Bar lines after start and up to stop."""
        for i, (at, length) in enumerate(meters):
            after = meters[i + 1][0] if i + 1 < len(meters) else None
            b = at + max(0, (start - at) // length) * length
            while b <= stop and (after is None or b < after):
                if b > start:
                    yield b
                b += length

    for voice in document.get("voices", []):
        vid = voice["id"]
        mine = lambda items: [i for i in items if vid in i.get("voices", [vid])]
        chords = {}
        for e in document["events"]:
            if e["voice"] == vid:
                signs = tuple(marks.get(e["id"], {}).get("articulations", [])) + (("fermata",) if marks.get(e["id"], {}).get("fermata") else ()) + tuple(techniques.get(e["id"], []))
                kind = e.get("kind", "note" if "pitch" in e else "unpitched")
                key = (_rational(e["at"]), _rational(e["duration"]), signs) + (() if kind == "note" else (kind, e["id"]))
                chords.setdefault(key, []).append(e)
        lanes = []
        for key, group in sorted(chords.items(), key=lambda kv: kv[0][:2]):
            lane = next((l for l in lanes if l[-1][0][0] + l[-1][0][1] <= key[0]), None)
            if lane is None:
                lanes.append(lane := [])
            lane.append((key, group))
        loud = [(_rational(m["at"]), 1, "!" + m["mark"]) for m in mine(notation.get("dynamics", []))]
        for s in mine(shaping.get("swells", [])):
            loud += [(_rational(s["from"]), 2, "<" + s["mark"]), (_rational(s["to"]), 0, ">")]
        loud.sort()
        for number, lane in enumerate(lanes or [[]]):
            at, row, rows = F(0), [], []
            owner = {e["id"]: k for k, (_, group) in enumerate(lane) for e in group}
            pending = loud if number == 0 else []

            def move(to):
                """Advance over silence, writing marks and bar lines on the way."""
                nonlocal at, pending
                while at < to or any(p[0] == at for p in pending):
                    row.extend(p[2] for p in pending if p[0] == at)
                    pending = [p for p in pending if p[0] != at]
                    if at == to:
                        break
                    step = min([to, *(p[0] for p in pending if at < p[0] < to), *bars(at, to)])
                    row.append(f"_:{step - at}")
                    at = step
                    line_break()

            def line_break():
                nonlocal row
                if at and at in bars(at - F(1, 10 ** 9), at):
                    rows.append(" ".join(row) + " |")
                    row = []

            for k, (key, group) in enumerate(lane):
                move(key[0])
                head = group[0]
                for item in graces.get(head["id"], []):
                    p = [name(x) for x in item["pitches"]]
                    row.append("~" + (p[0] if len(p) == 1 else "[" + " ".join(p) + "]"))
                    lost.extend(["grace-note types and slashes"] if set(item) - {"pitches"} else [])
                follows = lane[k + 1][1][0]["id"] if k + 1 < len(lane) else None
                if head["id"] in starts and starts[head["id"]] in owner and owner[starts[head["id"]]] > k and lane[owner[starts[head["id"]]]][1][0]["id"] == starts[head["id"]]:
                    row.append("(")
                    done["slurs"] += 1
                    closing = starts[head["id"]]
                    lane[owner[closing]][1][0].setdefault("_close", 0)
                kind = head.get("kind", "note" if "pitch" in head else "unpitched")
                if kind == "note":
                    body = name(head["pitch"]) if len(group) == 1 else "[" + " ".join(name(e["pitch"]) for e in group) + "]"
                elif kind == "rest":
                    body = "r"
                else:
                    sound = head["unpitched"]["sound"]
                    body = "*" + sound if sound in registry()["sounds"] else "*(" + re.sub(r"[()\s]+", "-", sound.removeprefix("other: ")) + ")"
                row.append(f"{body}:{key[1]}" + "".join("." + s for s in key[2]))
                row.extend(text(l["text"]) for l in marks.get(head["id"], {}).get("lyrics", []))
                lost.extend(["verse numbers and hyphens of lyrics"] if any(set(l) - {"text"} for l in marks.get(head["id"], {}).get("lyrics", [])) else [])
                if "_close" in head:
                    row.append(")")
                    del head["_close"]
                if glides.get(head["id"]) == follows and follows:
                    row.append("->")
                    done["glides"] += 1
                at = key[0] + key[1]
                line_break()
            if pending:
                move(max(p[0] for p in pending))
            if row:
                rows.append(" ".join(row))
            if rows:
                out += ["", f"{names[vid]}:"] + ["  " + r for r in rows if r]
    if done["slurs"] < len(starts) or len(starts) < len(notation.get("slurs", [])):
        lost.append("some slurs (overlapping, or between separate lines)")
    if done["glides"] < len(glides):
        lost.append("some glides")
    if any("before" not in g for g in ext.get("omc.grace/0.1", {}).get("groups", [])):
        lost.append("grace notes with no note after them")
    return "\n".join(l for i, l in enumerate(out) if l or i > 2) + "\n", list(dict.fromkeys(lost))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("compile", "show"))
    parser.add_argument("file", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args(argv)
    try:
        if args.command == "compile":
            document = compile_source(args.file.read_text(encoding="utf-8"), args.file.name.split(".")[0] or "piece")
            result = re.sub(r"\[\s+(-?\d+),\s+(\d+)\s+\]", r"[\1, \2]", json.dumps(document, ensure_ascii=False, indent=2)) + "\n"
        else:
            result, lost = show(load_document(args.file))
            for item in lost:
                print(f"not written: {item}", file=sys.stderr)
        if args.output:
            args.output.write_text(result, encoding="utf-8")
            print(f"{args.output}: written")
        else:
            sys.stdout.write(result)
        return 0
    except (OSError, ValueError, ArithmeticError, RecursionError) as error:
        print(f"{args.file}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
