"""Turn an Open Music Core score into an exact performance plan, or a sketch in sound.

  python omc_perform.py check FILE        is everything a performer needs written?
  python omc_perform.py plan FILE         start, end, frequency and level of each sound
  python omc_perform.py wav FILE OUT.wav  a simple synthesised sketch for checking by ear

The rules are in PRODUCTION.md. Two programs that follow them get the same plan from
the same score. The sketch uses plain synthetic tones, not real instruments.
"""
from __future__ import annotations

import argparse
from array import array
import json
import math
from pathlib import Path
import random
import sys
import wave

from omc_validate import ROOT, _rational, extension_errors, load_document, validate_document

LEVELS = dict(n=0, pppppp=4, ppppp=8, pppp=12, ppp=20, pp=33, p=49, mp=64, mf=80, f=96, ff=112, fff=120, ffff=124, fffff=126, ffffff=127)
# Marks that colour one attack: (level of that attack, level afterwards or None for unchanged)
ATTACKS = dict(fp=("f", "p"), pf=("p", "f"), sf=(16, None), sfz=(16, None), sffz=(24, None), fz=(16, None), rf=(12, None), rfz=(12, None),
               sfp=(16, "p"), sfpp=(16, "pp"), sfzp=(16, "p"))
SHORTEN = {"staccatissimo": 0.25, "staccato": 0.5, "spiccato": 0.5, "detached-legato": 0.75}
SEMITONES = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)


def registry():
    return load_document(ROOT / "extensions/omc.instruments/0.1/instruments.json")


def strokes():
    return load_document(ROOT / "extensions/omc.strokes/0.1/vocabulary.json")["sounds"]


def tuning(document):
    """The newest tuning the document carries."""
    return extension(document, "omc.tuning/0.2") or extension(document, "omc.tuning/0.1")


def extension(document, name):
    return document.get("extensions", {}).get(name, {})


def kind(event):
    return event.get("kind", "note" if "pitch" in event else "unpitched")


def missing(document):
    """What a performer would have to guess; an empty list means production-ready."""
    gaps = []
    known = registry()
    named = {**known["sounds"], **strokes(), **extension(document, "omc.strokes/0.1").get("sounds", {})}
    tuned = extension(document, "omc.tuning/0.2").get("scales", {})
    instruments = extension(document, "omc.instruments/0.1").get("voices", {})
    marks = extension(document, "omc.notation/0.1").get("dynamics", [])
    first = {}
    for event in document["events"]:
        if kind(event) == "rest":
            continue
        voice = event.get("voice")
        if voice is None:
            gaps.append(f"event {event['id']}: no voice")
            continue
        at = _rational(event["at"])
        first[voice] = min(at, first.get(voice, at))
        if kind(event) == "note" and voice not in instruments:
            gaps.append(f"voice {voice}: no instrument in omc.instruments/0.1")
        if kind(event) == "unpitched" and event["unpitched"]["sound"] not in named and not event["unpitched"]["sound"].startswith("other: "):
            gaps.append(f"event {event['id']}: sound {event['unpitched']['sound']!r} is not in the lists; define it in omc.strokes/0.1 or use 'other: description'")
        if "scale" in event.get("pitch", {}) and event["pitch"]["scale"] not in tuned:
            gaps.append(f"scale {event['pitch']['scale']}: no tuning in omc.tuning/0.2")
    for voice, at in first.items():
        if not any(_rational(m["at"]) <= at and voice in m.get("voices", [voice]) and settles(m["mark"]) for m in marks):
            gaps.append(f"voice {voice}: no dynamic mark at or before its first sound")
    letters = [e for e in document["events"] if "step" in e.get("pitch", {})]
    if "reference" not in tuning(document) and (letters or any("step" in s["tonic"] for s in tuned.values())):
        gaps.append("no reference pitch in omc.tuning/0.2")
    return list(dict.fromkeys(gaps))


def settles(mark):
    return mark in LEVELS or ATTACKS[mark][1] is not None


class Clock:
    """Seconds at a position in quarter notes, with ramps and fermatas."""

    def __init__(self, document):
        points = {_rational(m["at"]): float(_rational(m["bpm"]) * _rational(m["beat"])) for m in document["timeline"]["tempo"]}
        ramps = {_rational(r["from"]): (_rational(r["to"]), float(_rational(r["bpm"]) * _rational(r["beat"])))
                 for r in extension(document, "omc.expression/0.1").get("tempo_ramps", [])}
        ends = {to for to, _ in ramps.values()}
        cuts = sorted(set(points) | set(ramps) | ends)
        self.pieces, tempo, elapsed, ramp = [], None, 0.0, None
        for i, at in enumerate(cuts):
            if ramp and at == ramp[0]:
                tempo, ramp = ramp[1], None
            tempo = points.get(at, tempo)
            start = tempo
            if at in ramps:
                ramp = ramps[at]
            stop = cuts[i + 1] if i + 1 < len(cuts) else None
            finish = ramp[1] if ramp else start
            # A ramp has no cut inside it, so this piece covers it completely.
            self.pieces.append((at, stop, start, finish, elapsed))
            if stop is not None:
                elapsed += self.span(float(stop - at), start, finish, float(stop - at))
        self.pauses = {}
        marks = extension(document, "omc.notation/0.1").get("events", {})
        for event in document["events"]:
            if marks.get(event["id"], {}).get("fermata"):
                a = _rational(event["at"])
                b = a + _rational(event["duration"])
                self.pauses[b] = max(self.pauses.get(b, 0.0), self.plain(b) - self.plain(a))

    @staticmethod
    def span(q, start, finish, length):
        """Seconds for the first q quarter notes of a piece of the given length."""
        if start == finish:
            return 60 * q / start
        slope = (finish - start) / length
        return 60 / slope * math.log((start + slope * q) / start)

    def plain(self, position):
        at, stop, start, finish, elapsed = next(p for p in reversed(self.pieces) if p[0] <= position)
        return elapsed + self.span(float(position - at), start, finish, float(stop - at) if stop is not None else 1.0)

    def seconds(self, position, after_pause=True):
        return self.plain(position) + sum(length for at, length in self.pauses.items() if at < position or (after_pause and at == position))


class Loudness:
    """Level from 0 to 127 for one voice at a position."""

    def __init__(self, document, voice):
        mine = lambda item: voice in item.get("voices", [voice])
        self.attacks, changes = {}, {}
        for mark in filter(mine, extension(document, "omc.notation/0.1").get("dynamics", [])):
            at, name = _rational(mark["at"]), mark["mark"]
            if name in LEVELS:
                changes[at] = LEVELS[name]
            else:
                self.attacks[at], later = ATTACKS[name]
                if later:
                    changes[at] = LEVELS[later]
        self.swells = []
        for swell in filter(mine, extension(document, "omc.expression/0.1").get("swells", [])):
            start, stop = _rational(swell["from"]), _rational(swell["to"])
            cut = min((at for at in changes if start < at < stop), default=None)
            self.swells.append((start, stop, LEVELS[swell["mark"]], cut))
        # The end of a swell sets the level, unless a mark stands there or cut it short.
        for start, stop, level, cut in self.swells:
            if cut is None:
                changes.setdefault(stop, level)
        self.changes = sorted(changes.items())

    def settled(self, position):
        return next((level for at, level in reversed(self.changes) if at <= position), LEVELS["mf"])

    def at(self, position, ending=False):
        """ending asks for the level just before a position."""
        for start, stop, level, cut in self.swells:
            limit = stop if cut is None else cut
            if (start < position <= limit) if ending else (start <= position < limit):
                base = self.settled(start)
                return base + (level - base) * float((position - start) / (stop - start))
        if ending:
            return next((level for at, level in reversed(self.changes) if at < position), LEVELS["mf"])
        return self.settled(position)

    def attack(self, position):
        level, mark = self.at(position), self.attacks.get(position)
        return level if mark is None else LEVELS[mark] if isinstance(mark, str) else level + mark


def frequency(document):
    body = tuning(document)
    octave = float(_rational(body.get("octave", [1200, 1])))
    reference = body.get("reference", dict(step="A", octave=4, hz=[440, 1]))
    offsets = {}
    for item in body.get("offsets", []):
        for voice in item.get("voices", [None]):
            offsets[item["step"], _rational(item.get("alter", [0, 1])), voice] = float(_rational(item["cents"]))
    plain = lambda p: octave * int(p["octave"]) + 100 * (SEMITONES[p["step"]] + float(_rational(p.get("alter", [0, 1]))))

    def letter(pitch, voice):
        key = (pitch["step"], _rational(pitch.get("alter", [0, 1])))
        cents = offsets.get((*key, voice), offsets.get((*key, None), 0.0))
        return float(_rational(reference["hz"])) * 2 ** ((plain(pitch) - plain(reference) + cents) / 1200)

    def hz(pitch, voice):
        if "step" in pitch:
            return letter(pitch, voice)
        scale = body.get("scales", {}).get(pitch["scale"])
        if scale is None:
            raise ValueError(f"scale {pitch['scale']!r} has no tuning in omc.tuning/0.2, so its frequencies are unknown")
        tonic = float(_rational(scale["tonic"]["hz"])) if "hz" in scale["tonic"] else letter(scale["tonic"], voice)
        period = float(_rational(scale.get("period", [1200, 1])))
        return tonic * 2 ** ((period * int(pitch["octave"]) + float(_rational(scale["degrees"][pitch["degree"]]))) / 1200)
    return hz


def plan(document):
    """{"notes": [...], "assumed": [...]}: every sound in order, in seconds and hertz."""
    errors = validate_document(document) or extension_errors(document)
    if errors:
        raise ValueError("; ".join(errors[:5]))
    clock, hz = Clock(document), frequency(document)
    instruments = extension(document, "omc.instruments/0.1").get("voices", {})
    marks = extension(document, "omc.notation/0.1").get("events", {})
    shaping = extension(document, "omc.expression/0.1")
    velocity = extension(document, "omc.midi/0.1").get("events", {})
    graces = {g["before"]: g["notes"] for g in extension(document, "omc.grace/0.1").get("groups", []) if "before" in g}
    events = {e["id"]: e for e in document["events"]}
    glides = {g["from"]: g["to"] for g in shaping.get("glides", [])}
    bends = extension(document, "omc.inflection/0.1")
    pedal = [(_rational(p["from"]), _rational(p["to"]), p["voices"]) for p in shaping.get("pedal", [])]
    loudness, notes = {}, []
    for event in document["events"]:
        if kind(event) == "rest":
            continue
        voice = event.get("voice")
        level = loudness.setdefault(voice, Loudness(document, voice))
        start = _rational(event["at"])
        length = _rational(event["duration"])
        stop = start + length
        own = marks.get(event["id"], {})
        signs = own.get("articulations", [])
        push = 20 if "strong-accent" in signs else 10 if "accent" in signs else 0
        first = min(127.0, level.attack(start) + push)
        last = min(127.0, level.at(stop, ending=True))
        if event["id"] in velocity:
            first = last = float(velocity[event["id"]]["velocity"])
        common = dict(event=event["id"], voice=voice)
        if voice in instruments and kind(event) == "note":
            common["instrument"] = instruments[voice]["instrument"]
        # Grace notes start on the beat and take their time from the main note.
        group = graces.get(event["id"], [])
        if group:
            each = min(length / (2 * len(group)), type(length)(1, 8))
            for item in group:
                for pitch in item["pitches"]:
                    notes.append(dict(common, grace=True, start=clock.seconds(start), end=clock.seconds(start + each, False),
                                      hz=hz(pitch, voice), level=[first, first]))
                start += each
        begin = clock.seconds(start)
        end = clock.seconds(stop)  # a fermata holds everything that ends with it
        end = begin + (end - begin) * min([SHORTEN.get(s, 1.0) for s in signs], default=1.0)
        for down, up, voices in pedal:
            if voice in voices and down < stop <= up:
                end = max(end, clock.seconds(up, False))
        note = dict(common, start=begin, end=end)
        if kind(event) == "note":
            note["hz"] = hz(event["pitch"], voice)
            if event["id"] in glides:
                target = events[glides[event["id"]]]
                note["glide_to_hz"] = hz(target["pitch"], target.get("voice"))
            if event["id"] in bends.get("curves", {}):
                note["curve"] = [[round(clock.seconds(start + _rational(p["at"]), False) - begin, 6), round(float(_rational(p["cents"])), 4)] for p in bends["curves"][event["id"]]]
            if event["id"] in bends.get("vibrato", {}):
                wave = bends["vibrato"][event["id"]]
                note["vibrato"] = {"from": round(clock.seconds(start + _rational(wave.get("from", [0, 1])), False) - begin, 6),
                                   "rate": round(float(_rational(wave["rate"])), 6), "depth": round(float(_rational(wave["depth"])), 4)}
        else:
            note["sound"] = event["unpitched"]["sound"]
        note["level"] = [first, last]
        if event["id"] in shaping.get("techniques", {}):
            note["techniques"] = shaping["techniques"][event["id"]]
        notes.append(note)
    order = {v["id"]: i for i, v in enumerate(document.get("voices", []))}
    notes.sort(key=lambda n: (round(n["start"], 9), order.get(n["voice"], len(order)), n["event"], not n.get("grace", False)))
    for note in notes:
        note.update({k: round(note[k], 6) for k in ("start", "end", "hz", "glide_to_hz") if k in note}, level=[round(x, 3) for x in note["level"]])
    return dict(notes=notes, assumed=missing(document))


# ---- a plain synthesiser

SPECTRUM = {"strings": (1, .6, .45, .3, .22, .15, .1), "winds": (1, .25, .3, .08, .06), "brass": (1, .8, .7, .5, .35, .25, .15),
            "voice": (1, .5, .2, .25, .1), "keyboards": (1, .45, .25, .15, .08), "electronic": (1, .5, .33, .25, .2, .16),
            "persian": (1, .7, .5, .35, .2, .12)}
RATE, TABLE = 32000, 2048


def bend(curve, wave, t):
    """Frequency ratio t seconds into a sound, from its curve of [seconds, cents] and its vibrato."""
    cents = 0.0
    if curve:
        if t <= curve[0][0]:
            cents = curve[0][1]
        elif t >= curve[-1][0]:
            cents = curve[-1][1]
        else:
            (t0, c0), (t1, c1) = next((a, b) for a, b in zip(curve, curve[1:]) if a[0] <= t < b[0])
            cents = c0 + (c1 - c0) * (t - t0) / (t1 - t0)
    if wave and t >= wave["from"]:
        cents += wave["depth"] * math.sin(2 * math.pi * wave["rate"] * (t - wave["from"]))
    return 2 ** (cents / 1200)


def synthesise(performance, path):
    instruments = registry()["instruments"]
    notes = performance["notes"]
    length = max((n["end"] for n in notes), default=0) + 1.5
    if length > 1200:
        raise ValueError("the sketch is limited to 20 minutes")
    mix = array("f", bytes(4 * int(length * RATE)))
    tables, noise = {}, random.Random(1)

    def table(family, hz):
        partials = SPECTRUM.get(family, (1, .5, .3, .15, .08))
        count = max(1, min(len(partials), int(RATE * .45 / hz)))
        if (family, count) not in tables:
            size = sum(partials)
            tables[family, count] = [sum(a * math.sin(2 * math.pi * (k + 1) * i / TABLE) for k, a in enumerate(partials[:count])) / size for i in range(TABLE)]
        return tables[family, count]

    for note in notes:
        about = instruments.get(note.get("instrument"), {"family": "", "tone": "sustained"})
        decaying = about["tone"] == "decaying" or "pizzicato" in note.get("techniques", [])
        start, held = int(note["start"] * RATE), max(1, int((note["end"] - note["start"]) * RATE))
        a, b = ((x / 127) ** 1.7 * .28 for x in note["level"])
        if "sound" in note:
            low = any(w in note["sound"] for w in ("kick", "bass", "tom", "dum", "taiko", "ge"))
            size, phase = int(RATE * (.35 if low else .12)), 0.0
            for i in range(min(size, len(mix) - start)):
                fade = math.exp(-6.0 * i / size)
                phase += (55 + 90 * math.exp(-30.0 * i / RATE)) / RATE
                value = math.sin(2 * math.pi * phase) if low else noise.uniform(-.6, .6)
                mix[start + i] += a * 1.6 * fade * value
            continue
        rise, tail = int(RATE * (.004 if decaying else .045)), int(RATE * (.25 if decaying else .09))
        wavetable, phase = table(about["family"], max(note["hz"], note.get("glide_to_hz", 0))), 0.0
        step, target = note["hz"] * TABLE / RATE, note.get("glide_to_hz", note["hz"]) * TABLE / RATE
        change = (target - step) / held
        drop = math.exp(-2.2 / RATE) if decaying else 1.0
        slope = 0.0 if decaying else (b - a) / held
        amp, live = a, 1.0
        curve, wobble = note.get("curve"), note.get("vibrato")
        for i in range(min(held + tail, len(mix) - start)):
            gain = amp * live
            if i < rise:
                gain *= i / rise
            if i >= held:
                gain *= 1 - (i - held) / tail
            else:
                amp += slope
                step += change
            mix[start + i] += gain * wavetable[int(phase) % TABLE]
            phase += step * bend(curve, wobble, i / RATE) if curve or wobble else step
            live *= drop
    peak = max(max(mix, default=0), -min(mix, default=0), 1e-9)
    scale = 32767 * min(1.0, .9 / peak)
    data = array("h", (int(x * scale) for x in mix))
    if sys.byteorder == "big":
        data.byteswap()
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(data.tobytes())
    return length


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "plan", "wav"))
    parser.add_argument("file", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args(argv)
    try:
        performance = plan(load_document(args.file))
        if args.command == "check":
            for gap in performance["assumed"]:
                print(f"  {gap}")
            print(f"{args.file}: " + ("NOT production-ready" if performance["assumed"] else "PRODUCTION-READY"))
            return int(bool(performance["assumed"]))
        if args.command == "plan":
            text = json.dumps(performance, ensure_ascii=False, indent=1) + "\n"
            args.output.write_text(text, encoding="utf-8") if args.output else sys.stdout.write(text)
            return 0
        if not args.output:
            raise ValueError("wav needs an output file")
        print(f"{args.output}: {synthesise(performance, args.output):.1f} seconds")
        return 0
    except (OSError, ValueError, ArithmeticError, RecursionError) as error:
        print(f"{args.file}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
