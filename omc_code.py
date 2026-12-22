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

from omc_perform import ATTACKS, LEVELS, registry, strokes
from omc_validate import CURRENT, _rational, extension_errors, load_document, validate_document

ALTER = {"": F(0), "#": F(1), "b": F(-1), "##": F(2), "bb": F(-2), "k": F(-1, 2), "s": F(1, 2)}
SIGN = {v: k for k, v in ALTER.items()}
NUMBER = r"[0-9]+(?:/[0-9]+)?"
PITCH = rf"([A-G])(##|bb|#|b|k|s|\{{-?{NUMBER}\}})?(-1|[0-9])"
DEGREE = r"'([A-Za-z0-9]+)([+-][0-9])?"
SIGNED = rf"[+-]?{NUMBER}"
STROKE = dict(place=("centre", "between", "edge", "rim", "shell", "other"), ring=("open", "damped"), register=("low", "middle", "high"),
              **{"with": ("palm", "fingers", "fingertip", "thumb", "fist", "stick", "mallet", "brush", "other")})
ARTICULATIONS = ("accent", "strong-accent", "staccato", "staccatissimo", "tenuto", "detached-legato", "spiccato")
TECHNIQUES = ("arco", "pizzicato", "col-legno", "sul-ponticello", "sul-tasto", "natural-harmonic", "tremolo", "flutter-tongue", "trill",
              "mute", "open", "palm-mute", "vibrato", "no-vibrato", "whisper", "falsetto", "riz")
MODES = ("major", "minor", "ionian", "dorian", "phrygian", "lydian", "mixolydian", "aeolian", "locrian")
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\[[^\]]*\][^\s"]*|\*\([^)"]*\)[^\s"]*|[^\s"]+')
EVENT = re.compile(rf"(~)?(\[[^\]]*\]|{PITCH}|{DEGREE}|r|_|\*[A-Za-z0-9-]+|\*\([^)]*\))(?::({NUMBER}))?((?:\.[a-z-]+)*)")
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
        self.scales, self.scale_tuning, self.voice_scale, self.sounds, self.octave = {}, {}, {}, {}, None
        self.curves, self.vibrato, self.levels = {}, {}, {}
        self.swing, self.spans, self.passages = [], [], []

    def run(self, header, blocks):
        at, version = F(0), False
        for tokens in header:
            words, line = [t for t, _ in tokens], tokens[0][1]
            if not version:
                if words not in (["omc", "0.6"], ["omc", "0.5"]):
                    fail(line, "the first line must be: omc 0.6")
                version = True
                continue
            at = self.header(words, line, at)
        if not version:
            raise CodeError("line 1: the first line must be: omc 0.6")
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
        elif word == "meter" and rest and (rest[0] == "free" or re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", rest[0])):
            marker, more = dict(at=pair(at)), rest[1:]
            if rest[0] == "free":
                marker["free"] = True
            else:
                marker["numerator"], marker["denominator"] = map(int, rest[0].split("/"))
                if more and re.fullmatch(r"[1-9][0-9]*(\+[1-9][0-9]*)+", more[0]):
                    marker["groups"] = [int(x) for x in more.pop(0).split("+")]
            if more and more[0] == "for" and more[1:]:
                marker["voices"], more = more[1:], []
            if more:
                fail(line, "write: meter 7/8 3+2+2 for VOICE ..., or: meter free")
            self.meter.append(marker)
        elif word == "swing" and rest:
            options = self.options(rest[1:], line, ("unit", "until", "for"))
            if not {"unit", "until"} <= set(options):
                fail(line, "write: at 8 swing 2 unit 1/2 until 24")
            span = {"from": pair(at), "to": pair(fraction(self.one(options, "until", line), line)), "unit": pair(fraction(self.one(options, "unit", line), line)),
                    "ratio": pair(fraction(rest[0], line))}
            if "for" in options:
                span["voices"] = options["for"]
            self.swing.append(span)
        elif word in ("section", "phrase") and rest:
            options = self.options(rest[1:], line, ("until", "returns", "varied", "for"))
            if "until" not in options:
                fail(line, f'write: at 0 {word} A "name" until 16')
            span = {"id": rest[0], "kind": word, "from": pair(at), "to": pair(fraction(self.one(options, "until", line), line))}
            if options[""]:
                span["name"] = self.one(options, "", line)
            if "returns" in options:
                span["returns"] = self.one(options, "returns", line)
            if "varied" in options:
                if options["varied"]:
                    fail(line, "varied takes no value")
                span["varied"] = True
            if "for" in options:
                span["voices"] = options["for"]
            self.spans.append(span)
        elif word == "open" and rest:
            options = self.options(rest[1:], line, ("until", "for", "scale", "low", "high", "sounds"))
            if not {"until", "for"} <= set(options) or not options["for"] or len(options[""]) != 1:
                fail(line, 'write: at 12 open solo for sitar until 20 "what to play"')
            passage = {"id": rest[0], "from": pair(at), "to": pair(fraction(self.one(options, "until", line), line)), "voices": options["for"], "instruction": options[""][0]}
            if "scale" in options:
                passage["scale"] = self.one(options, "scale", line)
            for key, name in (("low", "lowest"), ("high", "highest")):
                if key in options:
                    passage[name] = read_pitch(self.one(options, key, line), line)
            if "sounds" in options:
                passage["sounds"] = options["sounds"]
            self.passages.append(passage)
        elif word == "scale":
            self.scale(rest, line)
        elif word == "sound":
            self.sound(rest, line)
        elif word == "octave" and len(rest) == 1:
            self.octave = pair(fraction(rest[0], line))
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

    @staticmethod
    def options(words, line, keys):
        """{"": [texts in quotes], key: [words after it]} for words such as: "text" until 8 for a b"""
        found, current = {"": []}, None
        for word in words:
            if word.startswith('"'):
                found[""].append(unquote(word, line))
                current = None
            elif word in keys:
                if word in found:
                    fail(line, f"{word!r} is given twice")
                current = found[word] = []
            elif current is None:
                fail(line, f"cannot read {word!r} here")
            else:
                current.append(word)
        return found

    @staticmethod
    def one(options, key, line):
        if len(options[key]) != 1:
            fail(line, f"{key or 'a text in quotes'!r} takes exactly one value")
        return options[key][0]

    def pitch(self, voice, text, line):
        m = re.fullmatch(DEGREE, text)
        if not m:
            return read_pitch(text, line)
        scale = self.voice_scale.get(voice)
        if scale is None:
            fail(line, f"{text!r} is a degree of a scale, but voice {voice!r} names no scale; write: voice {voice} = INSTRUMENT scale NAME")
        if m[1] not in self.scales[scale]["degrees"]:
            fail(line, f"scale {scale!r} has no degree {m[1]!r}")
        return dict(scale=scale, degree=m[1], octave=int(m[2] or 0))

    def scale(self, rest, line):
        """scale NAME [from HZ-or-PITCH] [period CENTS] = degree[:cents] ..."""
        if "=" not in rest or not rest[0] or rest[0] in ("from", "period", "="):
            fail(line, "write: scale NAME from 440 = do:0 re:204 ...")
        name, cut = rest[0], rest.index("=")
        options, degrees = rest[1:cut], rest[cut + 1:]
        if name in self.scales:
            fail(line, f"scale {name!r} is declared twice")
        tuned, tonic, period = {}, None, None
        while options:
            if options[0] == "from" and options[1:]:
                tonic = read_pitch(options[1], line) if re.fullmatch(PITCH, options[1]) else dict(hz=pair(fraction(options[1], line)))
            elif options[0] == "period" and options[1:]:
                period = pair(fraction(options[1], line))
            else:
                fail(line, f"cannot read {' '.join(options)!r}")
            options = options[2:]
        names = []
        for item in degrees:
            m = re.fullmatch(rf"([A-Za-z0-9]+)(?::({NUMBER}))?", item)
            if not m or m[1] in names:
                fail(line, f"bad or repeated degree {item!r}; a degree is letters and digits, with its cents after a colon")
            names.append(m[1])
            if m[2]:
                tuned[m[1]] = pair(fraction(m[2], line, False))
        if not names:
            fail(line, "a scale needs at least one degree")
        self.scales[name] = dict(degrees=names)
        if tuned or tonic or period:
            if len(tuned) != len(names) or tonic is None:
                fail(line, "to tune a scale, give 'from' and the cents of every degree")
            self.scale_tuning[name] = dict(tonic=tonic, **({"period": period} if period else {}), degrees=tuned)

    def sound(self, rest, line):
        """sound NAME = "instrument" "description" [with X] [place X] [ring X] [register X] [of A B ...]"""
        if len(rest) < 4 or rest[1] != "=" or not rest[2].startswith('"') or not rest[3].startswith('"') or not re.fullmatch(r"[A-Za-z0-9-]+", rest[0]):
            fail(line, 'write: sound NAME = "instrument" "how it is struck"')
        entry, more = dict(instrument=unquote(rest[2], line), description=unquote(rest[3], line)), rest[4:]
        while more:
            if more[0] == "of" and len(more) >= 3:
                entry["of"], more = more[1:], []
            elif more[0] in STROKE and more[1:] and more[1] in STROKE[more[0]]:
                entry[more[0]], more = more[1], more[2:]
            else:
                fail(line, f"cannot read {' '.join(more)!r}")
        if rest[0] in self.sounds:
            fail(line, f"sound {rest[0]!r} is defined twice")
        self.sounds[rest[0]] = entry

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
            elif more[0] == "scale" and more[1:]:
                if more[1] not in self.scales:
                    fail(line, f"scale {more[1]!r} is not declared; declare it above the voice")
                self.voice_scale[name] = more[1]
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

    def bar_at(self, position, voice):
        marker = max((m for m in self.meter if _rational(m["at"]) <= position and voice in m.get("voices", [voice])), key=lambda m: (_rational(m["at"]), "voices" in m))
        if "free" in marker:
            return F(0), None
        length = F(4 * marker["numerator"], marker["denominator"])
        return (position - _rational(marker["at"])) % length, length

    def block(self, voice, tokens):
        at, last, line = F(0), None, 0
        slur, swell, grace, glide, need_slur = None, None, [], None, None
        for text, line in tokens:
            if text == "|":
                inside, length = self.bar_at(at, voice)
                if inside:
                    fail(line, f"{voice}: the bar does not add up; it is {length} quarter notes long and this bar line comes after {inside}")
            elif text.startswith("@"):
                at = fraction(text[1:], line, False)
            elif text.startswith('"'):
                if last is None:
                    fail(line, "a syllable must follow its note")
                self.marks.setdefault(last, {}).setdefault("lyrics", []).append(dict(text=unquote(text, line)))
            elif re.fullmatch(r"(vib|bend|level)\(.*\)", text):
                if last is None or ("pitch" not in self.events[-1] and not text.startswith("level")):
                    fail(line, f"{text.split('(')[0]} must follow a {'note' if text.startswith('level') else 'pitched note'}")
                own = [e for e in self.events if e["voice"] == voice and _rational(e["at"]) == at - length]
                parts = text[text.index("(") + 1:-1].split(",")
                if text.startswith("vib"):
                    if len(parts) not in (2, 3) or not all(re.fullmatch(NUMBER, x) for x in parts):
                        fail(line, "write: vib(RATE,DEPTH) in cycles per second and cents, with an optional start")
                    wave = dict(rate=pair(fraction(parts[0], line)), depth=pair(fraction(parts[1], line)))
                    if parts[2:]:
                        wave["from"] = pair(fraction(parts[2], line, False))
                    for e in own:
                        self.vibrato[e["id"]] = wave
                else:
                    points, value = [], "cents" if text.startswith("bend") else "add"
                    for x in parts:
                        m = re.fullmatch(rf"({NUMBER}):({SIGNED})", x)
                        if not m:
                            fail(line, f"write: {text.split('(')[0]}(0:0,1/2:-50,1:0) as time:amount points, with no spaces")
                        points.append({"at": pair(F(m[1])), value: pair(F(m[2]))})
                    for e in own:
                        (self.curves if value == "cents" else self.levels)[e["id"]] = points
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
                is_grace, what, signs = m[1], m[2], [s for s in m[9].split(".") if s]
                pitches = [self.pitch(voice, p, line) for p in what[1:-1].split()] if what.startswith("[") else [self.pitch(voice, what, line)] if what[0] in "ABCDEFG'" else None
                if pitches == []:
                    fail(line, "an empty chord")
                if is_grace:
                    if pitches is None or m[8] or signs:
                        fail(line, "a grace note is ~ and a pitch, with no length")
                    grace.append(dict(pitches=pitches))
                    continue
                if not m[8]:
                    fail(line, f"{text!r} has no length; write for example {what}:1")
                length = fraction(m[8], line)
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
            elif sound not in registry()["sounds"] and sound not in strokes() and sound not in self.sounds:
                fail(line, f"unknown sound {sound!r}; use a listed name, define it with 'sound', or write *(a description)")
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
        self.meter.sort(key=lambda m: _rational(m["at"]))
        d.update(timeline=timeline, voices=self.voices, events=sorted(self.events, key=lambda e: (_rational(e["at"]), order[e["voice"]])))
        ext = {}
        if self.instruments:
            ext["omc.instruments/0.1"] = dict(voices=self.instruments)
        if self.scales:
            d["scales"] = self.scales
        tuned = {k: v for k, v in (("reference", self.tuning), ("octave", self.octave), ("offsets", self.offsets), ("scales", self.scale_tuning)) if v}
        if tuned:
            ext["omc.tuning/0.2"] = tuned
        if self.sounds:
            ext["omc.strokes/0.1"] = dict(sounds=self.sounds)
        bends = {k: v for k, v in (("curves", self.curves), ("vibrato", self.vibrato), ("levels", self.levels)) if v}
        if bends:
            ext["omc.inflection/0.2" if self.levels else "omc.inflection/0.1"] = bends
        if self.swing:
            ext["omc.feel/0.1"] = dict(swing=self.swing)
        if self.spans:
            ext["omc.form/0.1"] = dict(spans=self.spans)
        if self.passages:
            ext["omc.open/0.1"] = dict(passages=self.passages)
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
        if "scale" in pitch:
            return "'" + pitch["degree"] + (f"{int(pitch['octave']):+d}" if int(pitch["octave"]) else "")
        alter = _rational(pitch.get("alter", [0, 1]))
        return pitch["step"] + (SIGN[alter] if alter in SIGN else f"{{{alter}}}") + (str(int(pitch["octave"])) if octave else "")

    written = {"omc.instruments/0.1", "omc.tuning/0.1", "omc.tuning/0.2", "omc.notation/0.1", "omc.expression/0.1", "omc.grace/0.1", "omc.provenance/0.1",
               "omc.strokes/0.1", "omc.inflection/0.1", "omc.inflection/0.2", "omc.feel/0.1", "omc.form/0.1", "omc.open/0.1"}
    uses = {}
    for e in document["events"]:
        if "pitch" in e:
            uses.setdefault(e.get("voice"), set()).add(e["pitch"].get("scale"))
    if any(len(s) > 1 for s in uses.values()):
        raise ValueError("a voice that mixes scales, or scales and letters, cannot be shown as code")
    if any(not re.fullmatch(r"[A-Za-z0-9]+", g) for s in document.get("scales", {}).values() for g in s["degrees"]) or any(re.search(r"\s", s) or s in ("from", "period", "=") for s in document.get("scales", {})):
        raise ValueError("these scale or degree names cannot be written as code")
    lost += [f"extension {n}" for n in sorted(ext) if n not in written]
    out = ["omc 0.6", f"id {document['id']}" if re.fullmatch(r"[^\s\"]+", document["id"]) else ""]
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
    out += [f"{placed(m)}meter " + ("free" if "free" in m else f"{int(m['numerator'])}/{int(m['denominator'])}" + (" " + "+".join(str(int(g)) for g in m["groups"]) if "groups" in m else "")) + scope(m)
            for m in line["meter"]]
    out += [f"{placed(m)}tempo {q(m['bpm'])}{beat(m)}" for m in line["tempo"]]
    shaping = ext.get("omc.expression/0.1", {})
    out += [f"at {q(r['from'])} ramp {q(r['bpm'])} until {q(r['to'])}{beat(r)}" for r in shaping.get("tempo_ramps", [])]
    out += [f"{placed(m)}key {int(m['fifths'])}{' ' + m['mode'] if 'mode' in m else ''}{scope(m)}" for m in line.get("key_signature", [])]
    if "end" in line:
        out.append(f"end {q(line['end'])}")
    tuning = ext.get("omc.tuning/0.2") or ext.get("omc.tuning/0.1", {})
    if "alter" in tuning.get("reference", {}):
        lost.append("the accidental of the reference pitch")
    if "octave" in tuning:
        out.append(f"octave {q(tuning['octave'])}")
    for scale, body in document.get("scales", {}).items():
        tuned = tuning.get("scales", {}).get(scale)
        head = f"scale {scale}"
        if tuned:
            head += " from " + (q(tuned["tonic"]["hz"]) if "hz" in tuned["tonic"] else name(tuned["tonic"])) + (f" period {q(tuned['period'])}" if "period" in tuned else "")
        out.append(head + " = " + " ".join(g + (":" + q(tuned["degrees"][g]) if tuned else "") for g in body["degrees"]))
        if "description" in body:
            lost.append(f"the description of scale {scale}")
    for sound, entry in ext.get("omc.strokes/0.1", {}).get("sounds", {}).items():
        if not re.fullmatch(r"[A-Za-z0-9-]+", sound):
            raise ValueError(f"sound {sound!r} cannot be written as code")
        out.append(f"sound {sound} = {text(entry['instrument'])} {text(entry['description'])}" + "".join(f" {k} {entry[k]}" for k in STROKE if k in entry) + (" of " + " ".join(entry["of"]) if "of" in entry else ""))
    bends = ext.get("omc.inflection/0.2") or ext.get("omc.inflection/0.1", {})
    plain = lambda s: bool(re.fullmatch(r"[^\s\"/]+", s)) and s not in ("until", "for", "returns", "varied", "scale", "low", "high", "sounds", "unit")
    for s in ext.get("omc.feel/0.1", {}).get("swing", []):
        out.append(f"at {q(s['from'])} swing {q(s['ratio'])} unit {q(s['unit'])} until {q(s['to'])}{scope(s)}")
    for s in ext.get("omc.form/0.1", {}).get("spans", []):
        if not plain(s["id"]) or ("returns" in s and not plain(s["returns"])):
            raise ValueError(f"span id {s['id']!r} cannot be written as code")
        out.append(f"at {q(s['from'])} {s['kind']} {s['id']}" + (" " + text(s["name"]) if "name" in s else "") + f" until {q(s['to'])}" +
                   (f" returns {s['returns']}" if "returns" in s else "") + (" varied" if "varied" in s else "") + scope(s))
    for s in ext.get("omc.open/0.1", {}).get("passages", []):
        if not plain(s["id"]) or not all(plain(x) for x in s.get("sounds", [])) or ("scale" in s and not plain(s["scale"])):
            raise ValueError(f"passage {s['id']!r} cannot be written as code")
        out.append(f"at {q(s['from'])} open {s['id']}{scope(s)} until {q(s['to'])} {text(s['instruction'])}" + (f" scale {s['scale']}" if "scale" in s else "") +
                   "".join(f" {k} {name(s[n])}" for k, n in (("low", "lowest"), ("high", "highest")) if n in s) + (" sounds " + " ".join(s["sounds"]) if "sounds" in s else ""))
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
                   (f" players {int(entry['players'])}" if "players" in entry else "") +
                   "".join(f" scale {s}" for s in uses.get(voice["id"], ()) if s))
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
    meters = []

    def bars(start, stop):
        """Bar lines after start and up to stop."""
        for i, (at, length) in enumerate(meters):
            after = meters[i + 1][0] if i + 1 < len(meters) else None
            if length is None:
                continue
            b = at + max(0, (start - at) // length) * length
            while b <= stop and (after is None or b < after):
                if b > start:
                    yield b
                b += length

    for voice in document.get("voices", []):
        vid = voice["id"]
        own = {}
        for m in sorted((m for m in line["meter"] if vid in m.get("voices", [vid])), key=lambda m: (_rational(m["at"]), "voices" in m)):
            own[_rational(m["at"])] = None if "free" in m else F(4 * int(m["numerator"]), int(m["denominator"]))
        meters = sorted(own.items())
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
                late = [p for p in pending if p[0] < at]
                if late:
                    # The language places marks between notes only.
                    row.extend(p[2] for p in late)
                    pending = [p for p in pending if p[0] >= at]
                    lost.append("the exact place of a mark that falls inside a note; it is written after the note")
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
                    body = "*" + sound if sound in registry()["sounds"] or sound in strokes() or sound in ext.get("omc.strokes/0.1", {}).get("sounds", {}) else None
                    if body is None:
                        words = sound.removeprefix("other: ")
                        exact = sound.startswith("other: ") and words == words.strip() and words and not re.search(r'[()"\n\r\t]|  ', words)
                        body = "*(" + (words if exact else re.sub(r"[()\s\"]+", "-", words)) + ")"
                        if not exact:
                            lost.append(f"the exact name of the sound {sound!r}")
                row.append(f"{body}:{key[1]}" + "".join("." + s for s in key[2]))
                row.extend(text(l["text"]) for l in marks.get(head["id"], {}).get("lyrics", []))
                if head["id"] in bends.get("vibrato", {}):
                    wave = bends["vibrato"][head["id"]]
                    row.append("vib(" + ",".join(q(wave[k]) for k in ("rate", "depth", "from") if k in wave) + ")")
                if head["id"] in bends.get("curves", {}):
                    row.append("bend(" + ",".join(f"{q(x['at'])}:{q(x['cents'])}" for x in bends["curves"][head["id"]]) + ")")
                if head["id"] in bends.get("levels", {}):
                    row.append("level(" + ",".join(f"{q(x['at'])}:{q(x['add'])}" for x in bends["levels"][head["id"]]) + ")")
                if len({json.dumps([bends.get(k, {}).get(e["id"]) for k in ("vibrato", "curves", "levels")], sort_keys=True) for e in group}) > 1:
                    lost.append("different bends on the notes of one chord")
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
