"""Can language models write and edit music reliably in OMC? A paired test.

Reading is easy for strong models. Here a model must return whole scores: three
edits of an existing piece and one piece written from a plain description. The
same tasks are given in OMC, ABC and MusicXML, and results are compared note by
note with an expected score computed from the generator.

  python benchmark/edit.py make OUTDIR [--seed N] [--rounds N]
  python benchmark/edit.py score OUTDIR ANSWERS...   (files named MODEL__FORMAT.txt)

Each task ends in one of three ways: exact; rejected, when the format's reader
refuses the score, so the error is noticed; or silent, when the score reads
fine but the music is wrong. Silent errors are the dangerous ones.
"""
from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import json
from pathlib import Path
import random
import re
import sys

import bench
from omc_interop.musicxml import import_musicxml

BARS = 8
TASKS = ("transpose", "replace", "swap", "write")


def describe(length, pitch):
    return f"{bench.name(pitch) if pitch else 'rest'} for {length}"


def make_task(rng, kind, index):
    """(kind, source piece or None, instruction, expected notes, solved piece or None)."""
    piece = bench.make_piece(rng, index, BARS)
    voices = {v: list(notes) for v, notes in piece["voices"].items()}
    shift = 0
    moved = None
    if kind == "transpose":
        moved, shift = rng.choice(("v1", "v2")), rng.choice((-5, -4, -3, -2, 2, 3, 4, 5))
        text = (f"Transpose every note of {moved} {'up' if shift > 0 else 'down'} by {abs(shift)} semitones. "
                "Any correct enharmonic spelling is fine. Leave the other voice and the key signature unchanged.")
    elif kind == "replace":
        voice, bar = rng.choice(("v1", "v2")), rng.randrange(1, BARS - 1)
        other = bench.make_piece(rng, index, 1 + BARS)
        while other["bar"] != piece["bar"]:
            other = bench.make_piece(rng, index, 1 + BARS)
        new = [(bar, at, d, p) for b, at, d, p in other["voices"][voice] if b == bar]
        voices[voice] = [n for n in voices[voice] if n[0] < bar] + new + [n for n in voices[voice] if n[0] > bar]
        text = (f"Replace the whole of bar {bar + 1} in {voice} with these notes, lengths in quarter notes: "
                + ", ".join(describe(d, p) for _, _, d, p in new) + ". Change nothing else.")
    elif kind == "swap":
        first, second = sorted(rng.sample(range(BARS), 2))
        order = {first: second, second: first}
        voices = {v: sorted(((order.get(b, b), at, d, p) for b, at, d, p in notes), key=lambda n: n[:2])
                  for v, notes in voices.items()}
        text = f"Swap bar {first + 1} and bar {second + 1} in both voices. Every other bar stays where it is."
    else:
        key = f"{abs(piece['fifths'])} {'sharp' if piece['fifths'] > 0 else 'flat'}(s)" if piece["fifths"] else "no sharps or flats"
        lines = [f"Write this piece. Meter {piece['meter'][0]}/{piece['meter'][1]}, tempo 90 quarter notes per minute, "
                 f"key signature with {key}, two voices v1 and v2. Pitches are sounding pitches; lengths are in quarter notes."]
        for voice, notes in voices.items():
            for b in range(BARS):
                lines.append(f"{voice}, bar {b + 1}: " + ", ".join(describe(d, p) for bb, _, d, p in notes if bb == b))
        text = "\n".join(lines)
    expected = Counter((v, piece["bar"] * b + at, d, bench.height(p) + (shift if v == moved else 0))
                       for v, notes in voices.items() for b, at, d, p in notes if p)
    solution = dict(piece, voices=voices) if not moved else None
    return kind, None if kind == "write" else piece, text, expected, solution


def build(seed, rounds):
    rng = random.Random(seed)
    return [make_task(rng, kind, i) for i, kind in enumerate(TASKS * rounds, 1)]


def prompt(tasks, fmt):
    label = dict(omc="Open Music Core 0.4 JSON", abc="ABC notation", musicxml="MusicXML")[fmt]
    # One small sample shows the exact dialect to everyone, including for "write".
    sample = bench.make_piece(random.Random(0), 0, 2)
    parts = [f"Complete the tasks below. Every score is given, and must be returned, in {label}.",
             "Work without running code or using tools. Return each complete resulting score, not a summary or a "
             "fragment, after a line of the form === task N ===. Add no comments and no code fences. "
             "Keep v1 and v2 as separate voices, in that order.",
             "Format: " + bench.PRIMERS[fmt],
             "A short unrelated sample of the exact layout to use:\n" + bench.text_for(sample, fmt)]
    for i, (_, piece, text, *_) in enumerate(tasks, 1):
        parts.append(f"=== task {i} ===\n{text}" + (f"\n\n{bench.text_for(piece, fmt)}" if piece else ""))
    return "\n\n".join(parts) + "\n"


# ---- readers: text -> Counter of (voice, onset, duration, height)

def read_omc(text):
    doc = json.loads(text, object_pairs_hook=unique_members)
    errors = bench.validate_document(doc)
    if errors:
        raise ValueError("; ".join(errors[:2]))
    return [notes_of(doc["events"], lambda e: e.get("voice"))]


def unique_members(pairs):
    if len({k for k, _ in pairs}) != len(pairs):
        raise ValueError("duplicate JSON member")
    return dict(pairs)


def notes_of(events, voice):
    result = Counter()
    for e in events:
        if "pitch" in e:
            p = e["pitch"]
            height = 12 * int(p["octave"]) + bench.SEMITONES[p["step"]] + F(*map(int, p.get("alter", [0, 1])))
            result[voice(e), F(*map(int, e["at"])), F(*map(int, e["duration"])), height] += 1
    return result


def read_musicxml(text):
    doc, _ = import_musicxml(text.encode())
    return [notes_of(doc["events"], lambda e: "v" + re.match(r"p([0-9]+):", e["voice"])[1])]


NOTE = re.compile(r"(\^\^|\^|__|_|=)?([A-Ga-gz])([,']*)([0-9]*)(/+[0-9]*)?(-?)")
MAJOR = dict(Cb=-7, Gb=-6, Db=-5, Ab=-4, Eb=-3, Bb=-2, F=-1, C=0, G=1, D=2, A=3, E=4, B=5, **{"F#": 6, "C#": 7})


def read_abc(text):
    """The ABC subset the prompts use. Both common accidental scopes are tried."""
    return [parse_abc(text, scope) for scope in ("octave", "letter")]


def parse_abc(text, scope):
    unit = meter = fifths = voice = None
    at, state, ties, bar_start, result = {}, {}, {}, {}, Counter()
    for raw in text.splitlines():
        line = raw.split("%")[0].strip()
        if not line:
            continue
        field = re.match(r"([A-Za-z]):\s*(.*)", line)
        if field:
            key, value = field[1], field[2].strip()
            if key == "L":
                unit = 4 * F(value)
            elif key == "M":
                meter = 4 * F(value)
            elif key == "K":
                name = re.fullmatch(r"([A-G][b#]?)\s*(maj|major)?", value)
                if not name:
                    raise ValueError(f"unsupported key {value!r}")
                fifths = MAJOR[name[1]]
            elif key == "V":
                voice = value.split()[0]
                at.setdefault(voice, F(0))
                bar_start.setdefault(voice, F(0))
                state = {}
            continue
        if None in (unit, meter, fifths, voice):
            raise ValueError("music before L:, M:, K: and V:")
        pos = 0
        while pos < len(line):
            if line[pos].isspace():
                pos += 1
                continue
            bar = re.compile(r"\|\]|\|\||\|").match(line, pos)
            if bar:
                length = at[voice] - bar_start[voice]
                if length not in (0, meter):
                    raise ValueError(f"{voice}: bar of {length} quarter notes, meter needs {meter}")
                bar_start[voice], state, pos = at[voice], {}, bar.end()
                continue
            m = NOTE.match(line, pos)
            if not m:
                raise ValueError(f"unsupported ABC at {line[pos:pos + 10]!r}")
            pos = m.end()
            sign, letter, marks, number, slash, tie = m.groups()
            size = F(int(number or 1))
            if slash:
                digits = slash.strip("/")
                size /= int(digits) if digits else 2 ** len(slash)
            length = size * unit
            if letter == "z":
                at[voice] += length
                continue
            step = letter.upper()
            octave = (4 if letter.isupper() else 5) + marks.count("'") - marks.count(",")
            where = (step, octave) if scope == "octave" else step
            if sign:
                state[where] = {"^^": 2, "^": 1, "=": 0, "_": -1, "__": -2}[sign]
            height = 12 * octave + bench.SEMITONES[step] + state.get(where, bench.key_alter(step, fifths))
            start = at[voice]
            held = ties.pop(voice, None)
            if held:
                if held[2] != height:
                    raise ValueError("tie joins different pitches")
                start, length_so_far = held[0], held[1]
            else:
                length_so_far = F(0)
            at[voice] += length
            if tie:
                ties[voice] = (start, length_so_far + length, height)
            else:
                result[voice, start, length_so_far + length, height] += 1
    if ties:
        raise ValueError("unfinished tie")
    if any(at[v] - bar_start[v] not in (0, meter) for v in at):
        raise ValueError("last bar has the wrong length")
    return result


READERS = dict(omc=read_omc, abc=read_abc, musicxml=read_musicxml)


def split_reply(text):
    pieces = re.split(r"(?mi)^[^\w\n]*task[ \t]+([0-9]+)[^\w\n]*$", text)
    return {int(n): re.sub(r"(?m)^```.*$", "", body).strip() for n, body in zip(pieces[1::2], pieces[2::2])}


def mark(fmt, text, expected):
    """(outcome, share of notes right, detail)."""
    if not text:
        return "missing", 0.0, "no score returned"
    try:
        readings = READERS[fmt](text)
    except (ValueError, KeyError, TypeError, ArithmeticError, RecursionError) as error:
        return "rejected", 0.0, str(error)[:120]
    best = max(readings, key=lambda r: sum((r & expected).values()))
    right = sum((best & expected).values())
    share = 2 * right / (sum(best.values()) + sum(expected.values()))
    if best == expected:
        return "exact", 1.0, ""
    return "silent", share, f"{sum((expected - best).values())} expected notes missing, {sum((best - expected).values())} unexpected"


def score(outdir, files):
    meta = json.loads((outdir / "manifest.json").read_text())
    tasks = build(meta["seed"], meta["rounds"])
    totals = {f: Counter() for f in bench.FORMATS}
    for path in sorted(files):
        match = re.fullmatch(r"(.+)__(omc|abc|musicxml)", path.stem)
        if not match:
            raise ValueError(f"{path.name}: name answer files MODEL__FORMAT.txt")
        reply = split_reply(path.read_text(encoding="utf-8"))
        marks = [mark(match[2], reply.get(i), task[3]) for i, task in enumerate(tasks, 1)]
        counts = Counter(m[0] for m in marks)
        totals[match[2]].update(counts)
        print(f"{match[1]:10} {match[2]:9} exact {counts['exact']}/{len(tasks)}  silent {counts['silent']}  "
              f"rejected {counts['rejected']}  missing {counts['missing']}  notes right {sum(m[1] for m in marks) / len(marks):.1%}")
        for (kind, *_), (outcome, _, detail), i in zip(tasks, marks, range(1, len(tasks) + 1)):
            if outcome != "exact":
                print(f"    task {i} ({kind}): {outcome}: {detail}")
    print()
    for fmt, counts in totals.items():
        n = sum(counts.values())
        if n:
            low, high = bench.wilson(counts["exact"], n)
            print(f"ALL {fmt:9} exact {counts['exact']}/{n} (95% {low:.0%} to {high:.0%}), silent {counts['silent']}, "
                  f"rejected {counts['rejected']}, missing {counts['missing']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("make")
    make.add_argument("outdir", type=Path)
    make.add_argument("--seed", type=int, default=None, help="default: random")
    make.add_argument("--rounds", type=int, default=1, help="four tasks each")
    grade = sub.add_parser("score")
    grade.add_argument("outdir", type=Path)
    grade.add_argument("answers", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.command == "score":
            score(args.outdir, args.answers)
            return 0
        if args.rounds < 1:
            raise ValueError("--rounds must be at least 1")
        seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2 ** 32)
        (args.outdir / "prompts").mkdir(parents=True, exist_ok=False)
        (args.outdir / "manifest.json").write_text(json.dumps(dict(seed=seed, rounds=args.rounds)) + "\n")
        tasks = build(seed, args.rounds)
        for fmt in bench.FORMATS:
            text = prompt(tasks, fmt)
            (args.outdir / "prompts" / f"{fmt}.txt").write_text(text, encoding="utf-8")
            print(f"{fmt}: {len(text)} characters, {len(tasks)} tasks")
        return 0
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
