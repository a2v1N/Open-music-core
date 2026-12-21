"""Can language models read OMC better than ABC or MusicXML? A paired test.

The same generated pieces are written in each format and the same questions are
asked about each one. Answers are computed from the generator's own note list,
never from a converter. Pieces are random, so no model can know them already.

  python benchmark/bench.py make OUTDIR [--seed N] [--pieces N]
  python benchmark/bench.py score OUTDIR ANSWERS...   (files named MODEL__FORMAT.json)

See benchmark/README.md. Give models only OUTDIR/prompts, never the seed.
"""
from __future__ import annotations

import argparse
from fractions import Fraction as F
import json
from math import comb
from pathlib import Path
import random
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from omc_interop.musicxml import export_musicxml  # noqa: E402
from omc_validate import validate_document  # noqa: E402

FORMATS = ("omc", "abc", "musicxml")
STEPS = "CDEFGAB"
SEMITONES = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
SHARPS = "FCGDAEB"
METERS = ((4, 4), (3, 4), (6, 8))
KEYS = (-3, -2, -1, 0, 1, 2, 3)
BARS = 6
DURATIONS = (F(1, 4), F(1, 2), F(1, 2), F(3, 4), F(1), F(1), F(3, 2), F(2))
PRIMERS = dict(
    omc="Open Music Core JSON. Times and durations are [numerator, denominator] in quarter notes, "
        "from the start of the piece. alter is in semitones. Pitches are sounding pitches.",
    abc="ABC notation. L: is the unit note length. The K: signature applies to every note unless an "
        "accidental (^ sharp, _ flat, = natural) overrides it until the end of the bar. C is C4, c is C5.",
    musicxml="MusicXML. Durations count divisions of a quarter note. alter is in semitones.",
)


def key_alter(step, fifths):
    if fifths > 0 and step in SHARPS[:fifths]:
        return 1
    if fifths < 0 and step in SHARPS[fifths:]:
        return -1
    return 0


def make_piece(rng, index, bars=BARS):
    meter, fifths = rng.choice(METERS), rng.choice(KEYS)
    bar = F(4 * meter[0], meter[1])
    voices = {}
    for voice, (low, high) in (("v1", (30, 40)), ("v2", (20, 31))):
        position, notes = rng.randint(low + 3, high - 3), []
        for b in range(bars):
            at = F(0)
            while at < bar:
                length = rng.choice([d for d in DURATIONS if d <= bar - at])
                pitch = None
                if rng.random() > 0.15:
                    position = min(high, max(low, position + rng.randint(-4, 4)))
                    step, octave = STEPS[position % 7], position // 7
                    alter = key_alter(step, fifths)
                    if rng.random() < 0.15:
                        alter = rng.choice([a for a in (-1, 0, 1) if a != alter])
                    pitch = (step, octave, alter)
                notes.append((b, at, length, pitch))
                at += length
        voices[voice] = notes
    if any(sum(n[3] is not None for n in v) < 8 for v in voices.values()):
        return make_piece(rng, index, bars)
    return dict(id=f"piece-{index}", meter=meter, fifths=fifths, bar=bar, voices=voices)


def to_omc(piece):
    pair = lambda q: [q.numerator, q.denominator]
    events = []
    for voice, notes in piece["voices"].items():
        for b, at, length, pitch in notes:
            event = dict(id=f"e{len(events) + 1}", voice=voice, kind="note" if pitch else "rest",
                         at=pair(piece["bar"] * b + at), duration=pair(length))
            if pitch:
                event["pitch"] = dict(step=pitch[0], octave=pitch[1], **({"alter": [pitch[2], 1]} if pitch[2] else {}))
            events.append(event)
    events.sort(key=lambda e: (F(*e["at"]), e["voice"]))
    doc = dict(spec="open-music-core/0.4", id=piece["id"], timeline=dict(
        meter=[dict(at=[0, 1], numerator=piece["meter"][0], denominator=piece["meter"][1])],
        tempo=[dict(at=[0, 1], bpm=[90, 1], beat=[1, 1])],
        key_signature=[dict(at=[0, 1], fifths=piece["fifths"])]),
        voices=[{"id": v} for v in piece["voices"]], events=events)
    errors = validate_document(doc)
    if errors:
        raise AssertionError(errors)
    return doc


def omc_text(piece):
    """Compact JSON, one event per line: valid OMC without wasted whitespace."""
    doc = to_omc(piece)
    line = lambda x: json.dumps(x, separators=(",", ":"))
    head = {k: v for k, v in doc.items() if k != "events"}
    return line(head)[:-1] + ',"events":[\n' + ",\n".join(map(line, doc["events"])) + "\n]}"


def abc_text(piece):
    major = {-3: "Eb", -2: "Bb", -1: "F", 0: "C", 1: "G", 2: "D", 3: "A"}[piece["fifths"]]
    lines = ["X:1", f"T:{piece['id']}", f"M:{piece['meter'][0]}/{piece['meter'][1]}", "L:1/16", "Q:1/4=90", f"K:{major}"]
    for voice, notes in piece["voices"].items():
        bars = []
        for b in range(max(n[0] for n in notes) + 1):
            altered, tokens = set(), []
            for _, _, length, pitch in (n for n in notes if n[0] == b):
                units = length * 4
                size = "" if units == 1 else str(units)
                if pitch is None:
                    tokens.append("z" + size)
                    continue
                step, octave, alter = pitch
                sign = ""
                # Readers differ on how far an accidental reaches, so once a
                # letter is altered in a bar, spell out its sign every time.
                if step in altered or key_alter(step, piece["fifths"]) != alter:
                    sign = {1: "^", 0: "=", -1: "_"}[alter]
                    altered.add(step)
                letter = step if octave <= 4 else step.lower()
                letter += "," * (4 - octave) if octave < 4 else "'" * (octave - 5)
                tokens.append(sign + letter + size)
            bars.append(" ".join(tokens))
        lines += [f"V:{voice}", " | ".join(bars) + " |]"]
    return "\n".join(lines)


def text_for(piece, fmt):
    if fmt == "omc":
        return omc_text(piece)
    return abc_text(piece) if fmt == "abc" else export_musicxml(to_omc(piece))[0].decode()


def name(pitch):
    return pitch[0] + {1: "#", 0: "", -1: "b"}[pitch[2]] + str(pitch[1])


def height(pitch):
    return 12 * pitch[1] + SEMITONES[pitch[0]] + pitch[2]


def questions(piece, rng):
    """(id, skill, text, answer). Voices are v1 (first part) and v2 (second)."""
    bar, out = piece["bar"], []
    sounding = {v: [(bar * b + at, d, p) for b, at, d, p in ns if p] for v, ns in piece["voices"].items()}
    timeline = {v: [(bar * b + at, d, p) for b, at, d, p in ns] for v, ns in piece["voices"].items()}

    def add(skill, text, answer):
        out.append((f"{piece['id'].split('-')[1]}.{len(out) + 1}", skill, text, str(answer)))

    v = rng.choice(("v1", "v2"))
    n = rng.randrange(3, len(sounding[v]))
    add("pitch", f"Sounding pitch of note number {n + 1} in {v} (rests are not counted)?", name(sounding[v][n][2]))
    v = rng.choice(("v1", "v2"))
    add("count", f"How many notes are in {v} (rests are not counted)?", len(sounding[v]))
    v = rng.choice(("v1", "v2"))
    n = rng.randrange(4, len(sounding[v]))
    add("onset", f"At what time does note number {n + 1} in {v} start, in quarter notes from the start of the piece?", sounding[v][n][0])
    v = rng.choice(("v1", "v2"))
    at, length, pitch = rng.choice(timeline[v][3:])
    moment = at + length / 2
    add("vertical", f"What is {v} sounding exactly {moment} quarter notes after the start (pitch, or 'rest')?", name(pitch) if pitch else "rest")
    v = rng.choice(("v1", "v2"))
    n = rng.randrange(2, len(sounding[v]) - 1)
    add("interval", f"Semitones from note number {n + 1} to note number {n + 2} in {v} (negative if it falls)?",
        height(sounding[v][n + 1][2]) - height(sounding[v][n][2]))
    v = rng.choice(("v1", "v2"))
    add("range", f"Semitones between the lowest and highest note in {v}?",
        max(height(x[2]) for x in sounding[v]) - min(height(x[2]) for x in sounding[v]))
    v = rng.choice(("v1", "v2"))
    n = rng.randrange(4, len(sounding[v]))
    add("bar", f"In which bar (the first bar is 1) does note number {n + 1} in {v} start?", sounding[v][n][0] // bar + 1)
    v = rng.choice(("v1", "v2"))
    add("rests", f"Total length of all rests in {v}, in quarter notes?", sum((d for _, d, p in timeline[v] if p is None), F(0)))
    return out


def build(seed, count):
    rng = random.Random(seed)
    pieces = [make_piece(rng, i + 1) for i in range(count)]
    return [(piece, questions(piece, rng)) for piece in pieces]


def prompt(items, fmt):
    parts = ["Read the music below and answer every question. Work it out by reading: do not run code or use tools.",
             "Reply with one JSON object only, mapping each question number to a string, for example "
             '{"1.1": "F#4", "1.2": "12"}. Write pitches as letter, # or b if needed, and octave (C4 is middle C). '
             "Write times and lengths as whole numbers or fractions such as 7/2. If you cannot tell, answer \"unknown\".",
             "Format: " + PRIMERS[fmt]]
    for piece, qs in items:
        parts.append(f"=== {piece['id']} ===\n{text_for(piece, fmt)}\n\nQuestions:\n" + "\n".join(f"{q}: {t}" for q, _, t, _ in qs))
    return "\n\n".join(parts) + "\n"


def normalise(value):
    text = str(value).strip().replace("♯", "#").replace("♭", "b").replace("−", "-")
    if re.fullmatch(r"[A-Ga-g](#|b)?-?\d+", text):
        return text[0].upper() + text[1:]
    try:
        return F(text.lstrip("+").replace(" ", ""))
    except (ValueError, ZeroDivisionError):
        return text.lower()


def read_answers(path):
    text = path.read_text(encoding="utf-8")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"{path}: no JSON object found")
    return json.loads(text[start:end + 1])


def wilson(k, n, z=1.96):
    p = k / n
    centre, spread = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return (centre - spread) / (1 + z * z / n), (centre + spread) / (1 + z * z / n)


def sign_test(wins, losses):
    n = wins + losses
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(wins, losses) + 1)) / 2 ** n) if n else 1.0


def score(outdir, files):
    meta = json.loads((outdir / "manifest.json").read_text())
    qs = [q for _, items in build(meta["seed"], meta["pieces"]) for q in items]
    results = {}
    for path in files:
        if path.name == "manifest.json":
            continue
        match = re.fullmatch(r"(.+)__(omc|abc|musicxml)", path.stem)
        if not match:
            raise ValueError(f"{path.name}: name answer files MODEL__FORMAT.json, FORMAT one of {', '.join(FORMATS)}")
        answers = read_answers(path)
        results[match[1], match[2]] = {q: normalise(answers.get(q, "")) == normalise(a) for q, _, _, a in qs}
    models = sorted({m for m, _ in results})
    for model in models + (["ALL"] if len(models) > 1 else []):
        # Pool only models that answered all formats, so that the pairs match.
        pool = [m for m in models if all((m, f) in results for f in FORMATS)] if model == "ALL" else [model]
        if not pool:
            continue
        print(f"\n{model}")
        for fmt in FORMATS:
            marks = [ok for m in pool if (m, fmt) in results for ok in results[m, fmt].values()]
            if marks:
                low, high = wilson(sum(marks), len(marks))
                print(f"  {fmt:9} {sum(marks):4}/{len(marks):<4} {sum(marks) / len(marks):6.1%}  (95% {low:.0%} to {high:.0%})")
        for skill in dict.fromkeys(s for _, s, _, _ in qs):
            ids = [q for q, s, _, _ in qs if s == skill]
            cells = [f"{f} {sum(results[m, f][q] for m in pool for q in ids)}/{len(ids) * len(pool)}" for f in FORMATS if all((m, f) in results for m in pool)]
            print(f"    {skill:9} " + "  ".join(cells))
        for other in ("abc", "musicxml"):
            if all((m, f) in results for m in pool for f in ("omc", other)):
                pairs = [(results[m, "omc"][q], results[m, other][q]) for m in pool for q, *_ in qs]
                wins, losses = sum(a and not b for a, b in pairs), sum(b and not a for a, b in pairs)
                print(f"  omc vs {other}: only omc right {wins}, only {other} right {losses}, sign test p={sign_test(wins, losses):.3f}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("make")
    make.add_argument("outdir", type=Path)
    make.add_argument("--seed", type=int, default=None, help="default: random")
    make.add_argument("--pieces", type=int, default=5)
    grade = sub.add_parser("score")
    grade.add_argument("outdir", type=Path)
    grade.add_argument("answers", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.command == "score":
            score(args.outdir, args.answers)
            return 0
        if args.pieces < 1:
            raise ValueError("--pieces must be at least 1")
        seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2 ** 32)
        (args.outdir / "prompts").mkdir(parents=True, exist_ok=False)
        (args.outdir / "manifest.json").write_text(json.dumps(dict(seed=seed, pieces=args.pieces)) + "\n")
        items = build(seed, args.pieces)
        for fmt in FORMATS:
            text = prompt(items, fmt)
            (args.outdir / "prompts" / f"{fmt}.txt").write_text(text, encoding="utf-8")
            print(f"{fmt}: {len(text)} characters, {sum(len(q) for _, q in items)} questions")
        return 0
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
