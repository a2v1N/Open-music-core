"""Score one model's answer to the cross-model test.

  python benchmark/crossmodel/check.py ANSWER.txt [--json OUT.json] [--expected OLD.json]

ANSWER.txt is the model's reply as it came: the JSON object, with or without a code
block and text around it. Times must agree within a millisecond, frequencies within
one cent and levels within one, as PRODUCTION.md asks.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from omc_perform import missing, plan  # noqa: E402
from omc_validate import extension_errors, validate_document  # noqa: E402

HERE = Path(__file__).resolve().parent
SECONDS, CENTS, LEVEL = 0.001, 1.0, 1.0


def read_answer(text):
    """The first JSON object in the reply that has the expected members."""
    decoder = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(value, dict) and ("plans" in value or "document" in value):
            return value
    raise ValueError("no JSON object with 'plans' or 'document' found in the answer")


def cents(a, b):
    return abs(1200 * math.log2(a / b)) if a > 0 and b > 0 else math.inf


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def compare(want, got):
    """Differences between one expected sound and the one given; an empty list means it agrees."""
    wrong = []

    def near(name, a, b, limit, measure=lambda x, y: abs(x - y)):
        if not number(b):
            wrong.append(f"{name}: expected {a}, got {b!r}")
        elif measure(a, b) > limit:
            wrong.append(f"{name}: expected {a}, got {b}")

    near("start", want["start"], got.get("start"), SECONDS)
    near("end", want["end"], got.get("end"), SECONDS)
    for name in ("hz", "glide_to_hz"):
        if name in want:
            near(name, want[name], got.get(name), CENTS, cents)
        elif name == "glide_to_hz" and name in got:
            wrong.append("glide_to_hz: given, but this note has no glide")
    level = got.get("level")
    if not (isinstance(level, list) and len(level) == 2):
        wrong.append(f"level: expected two numbers, got {level!r}")
    else:
        for side, a, b in zip(("level at start", "level at end"), want["level"], level):
            near(side, a, b, LEVEL)
    if "curve" in want:
        curve = got.get("curve")
        if not (isinstance(curve, list) and len(curve) == len(want["curve"]) and all(isinstance(p, list) and len(p) == 2 for p in curve)):
            wrong.append(f"curve: expected {want['curve']}, got {curve!r}")
        else:
            for i, (a, b) in enumerate(zip(want["curve"], curve)):
                near(f"curve point {i + 1} time", a[0], b[0], SECONDS)
                near(f"curve point {i + 1} cents", a[1], b[1], CENTS)
    elif got.get("curve"):
        wrong.append("curve: given, but this note has none")
    if "vibrato" in want:
        wave = got.get("vibrato")
        if not isinstance(wave, dict):
            wrong.append(f"vibrato: expected {want['vibrato']}, got {wave!r}")
        else:
            near("vibrato from", want["vibrato"]["from"], wave.get("from"), SECONDS)
            near("vibrato rate", want["vibrato"]["rate"], wave.get("rate"), 0.001)
            near("vibrato depth", want["vibrato"]["depth"], wave.get("depth"), CENTS)
    elif got.get("vibrato"):
        wrong.append("vibrato: given, but this note has none")
    return wrong


def check_plan(want, got):
    """(number right, number expected, list of remarks)"""
    remarks, right = [], 0
    if not isinstance(got, list):
        return 0, len(want), ["no list of sounds given"]
    given = {}
    for item in got:
        if isinstance(item, dict) and isinstance(item.get("event"), str):
            given.setdefault(item["event"], item)
    for sound in want:
        if sound["event"] not in given:
            remarks.append(f"{sound['event']}: missing")
            continue
        wrong = compare(sound, given[sound["event"]])
        right += not wrong
        remarks += [f"{sound['event']}: {w}" for w in wrong]
    extra = sorted(set(given) - {s["event"] for s in want})
    remarks += [f"{name}: not an event of this score" for name in extra]
    return right, len(want), remarks


def check_document(expected, document):
    """Checks of the written score: each is (what, passed, remark)."""
    checks = []
    if not isinstance(document, dict):
        return [("a document was given", False, "none found")]
    try:
        errors = validate_document(document)
    except Exception as error:  # a document can be malformed in any way
        errors = [str(error)]
    checks.append(("is a valid OMC 0.6 document", not errors and document.get("spec") == "open-music-core/0.6", "; ".join(errors[:3])))
    if errors:
        return checks
    problems = extension_errors(document)
    checks.append(("its extensions keep their rules", not problems, "; ".join(problems[:3])))
    if problems:
        return checks
    gaps = missing(document)
    checks.append(("is production-ready", not gaps, "; ".join(gaps[:3])))
    want = expected["document"]
    checks.append(("scale declared with its degrees in order", document.get("scales", {}).get("five", {}).get("degrees") == want["scales"]["five"]["degrees"], ""))
    strip = lambda meters: [{k: (list(map(int, v)) if isinstance(v, list) else v) for k, v in m.items()} for m in meters]
    checks.append(("free time, then 5/8 grouped 3+2", strip(document["timeline"]["meter"]) == strip(want["timeline"]["meter"]), json.dumps(document["timeline"]["meter"])))
    try:
        sounds = plan(document)["notes"]
    except Exception as error:
        checks.append(("can be performed", False, str(error)))
        return checks
    used, right, remarks = set(), 0, []
    for sound in expected["plan"]:
        match = next((i for i, s in enumerate(sounds) if i not in used and s.get("voice") == sound["voice"] and abs(s["start"] - sound["start"]) <= SECONDS
                      and ("hz" in s) == ("hz" in sound)), None)
        if match is None:
            remarks.append(f"no sound in voice {sound['voice']} at {sound['start']} s")
            continue
        used.add(match)
        wrong = compare(sound, sounds[match])
        if "sound" in sound and sounds[match].get("sound") != sound["sound"]:
            wrong.append(f"sound: expected {sound['sound']}, got {sounds[match].get('sound')}")
        right += not wrong
        remarks += [f"{sound['voice']} at {sound['start']} s: {w}" for w in wrong]
    if len(sounds) > len(expected["plan"]):
        remarks.append(f"{len(sounds) - len(expected['plan'])} sound(s) too many")
    checks.append((f"sounds as described ({right} of {len(expected['plan'])})", right == len(expected["plan"]) and len(sounds) == len(expected["plan"]), "; ".join(remarks[:6])))
    return checks


def score(answer, expected=None):
    expected = json.loads(Path(expected or HERE / "expected.json").read_text())
    result = dict(model=str(answer.get("model", "not stated")), tools=str(answer.get("tools", "not stated")), plans={}, unclear=answer.get("unclear", []))
    plans = answer.get("plans") if isinstance(answer.get("plans"), dict) else {}
    for name in ("piece-1", "piece-2", "piece-3"):
        right, total, remarks = check_plan(expected[name]["plan"], plans.get(name))
        result["plans"][name] = dict(right=right, of=total, remarks=remarks)
    result["document"] = [dict(check=what, passed=bool(ok), remark=remark) for what, ok, remark in check_document(expected["written"], answer.get("document"))]
    result["sounds_right"] = sum(p["right"] for p in result["plans"].values())
    result["sounds"] = sum(p["of"] for p in result["plans"].values())
    result["document_passed"] = bool(result["document"]) and all(c["passed"] for c in result["document"]) and len(result["document"]) >= 6
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("answer", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--expected", type=Path, help="expected answers of an earlier round, kept beside its results")
    args = parser.parse_args(argv)
    try:
        result = score(read_answer(args.answer.read_text(encoding="utf-8")), args.expected)
    except (OSError, ValueError) as error:
        print(f"{args.answer}: {error}", file=sys.stderr)
        return 2
    print(f"Model: {result['model']}   Tools: {result['tools']}")
    for name, part in result["plans"].items():
        print(f"{name}: {part['right']} of {part['of']} sounds agree")
        for remark in part["remarks"]:
            print(f"   {remark}")
    print("written score: " + ("PASSED" if result["document_passed"] else "FAILED"))
    for item in result["document"]:
        print(f"   {'ok ' if item['passed'] else 'NO '} {item['check']}" + (f": {item['remark']}" if item["remark"] and not item["passed"] else ""))
    for remark in result["unclear"] if isinstance(result["unclear"], list) else [result["unclear"]]:
        print(f"unclear to the model: {remark}")
    if args.json:
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if result["sounds_right"] == result["sounds"] and result["document_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
