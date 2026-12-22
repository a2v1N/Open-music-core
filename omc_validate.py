"""Strict producer validation for Open Music Core 0.6, 0.5 and 0.4.

Run: python omc_validate.py examples/example-phrase-0.6.omc.json
The JSON Schema checks shape; the semantic pass checks relationships and exact time.
Registered extensions are checked too, and reported apart from the core.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from math import gcd
from pathlib import Path

from jsonschema import Draft202012Validator, validators

ROOT = Path(__file__).resolve().parent
CURRENT = "open-music-core/0.6"
VERSIONS = {"open-music-core/0.4": "0.4", "open-music-core/0.5": "0.5", CURRENT: "0.6"}
MODERN = ("open-music-core/0.5", CURRENT)  # versions with a canonical form
REGISTERED = ("omc.analysis/0.1", "omc.analysis/0.2", "omc.expression/0.1", "omc.feel/0.1", "omc.form/0.1", "omc.grace/0.1", "omc.inflection/0.1", "omc.inflection/0.2", "omc.instruments/0.1",
              "omc.midi/0.1", "omc.notation/0.1", "omc.open/0.1", "omc.provenance/0.1", "omc.strokes/0.1", "omc.tuning/0.1", "omc.tuning/0.2")
MAX_ALTER = 3  # semitones; beyond a triple accidental the letter name means nothing


def _unique_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object member {key!r}")
        result[key] = value
    return result


def _reject_constant(token):
    raise ValueError(f"invalid JSON number {token!r}")


def load_document(path):
    """Parse JSON without silently overwriting members or rounding decimals."""
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(
            stream, object_pairs_hook=_unique_members, parse_float=Decimal,
            parse_constant=_reject_constant,
        )


def _is_integer(checker, value):
    if isinstance(value, Decimal):
        return value.is_finite() and value == value.to_integral_value()
    return Draft202012Validator.TYPE_CHECKER.is_type(value, "integer")


ExactValidator = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine("integer", _is_integer),
)


def _pointer(parts):
    return "/" + "/".join(str(part).replace("~", "~0").replace("/", "~1") for part in parts) if parts else "/"


def _rational(value):
    return Fraction(int(value[0]), int(value[1]))


def semantic_errors(document):
    """Validate semantic rules on a document that has already passed the schema."""
    errors = []
    latest = document["spec"] in MODERN
    newest = document["spec"] == CURRENT

    def report(path, message):
        errors.append(f"{path}: {message}")

    def check_fraction(value, path):
        n, d = map(int, value)
        if gcd(n, d) != 1:
            report(path, "fraction must be reduced (including zero as [0,1])")
        return _rational(value)

    voice_ids = set()
    for i, voice in enumerate(document.get("voices", [])):
        identifier = voice["id"]
        if identifier in voice_ids:
            report(f"/voices/{i}/id", f"duplicate voice id {identifier!r}")
        voice_ids.add(identifier)

    event_ids = set()
    for i, event in enumerate(document["events"]):
        path = f"/events/{i}"
        identifier = event["id"]
        if identifier in event_ids:
            report(f"{path}/id", f"duplicate event id {identifier!r}")
        event_ids.add(identifier)
        if "voice" in event and event["voice"] not in voice_ids:
            report(f"{path}/voice", f"undeclared voice {event['voice']!r}")
        check_fraction(event["at"], f"{path}/at")
        check_fraction(event["duration"], f"{path}/duration")
        pitch = event.get("pitch", {})
        if "scale" in pitch:
            if pitch["scale"] not in document.get("scales", {}):
                report(f"{path}/pitch/scale", f"undeclared scale {pitch['scale']!r}")
            elif pitch["degree"] not in document["scales"][pitch["scale"]]["degrees"]:
                report(f"{path}/pitch/degree", f"scale {pitch['scale']!r} has no degree {pitch['degree']!r}")
        if "alter" in event.get("pitch", {}):
            alter = check_fraction(event["pitch"]["alter"], f"{path}/pitch/alter")
            if latest and abs(alter) > MAX_ALTER:
                report(f"{path}/pitch/alter", f"alteration must be within {MAX_ALTER} semitones of the letter")

    for name in ("meter", "tempo", "key_signature"):
        markers = document["timeline"].get(name, [])
        previous = None
        covered = set()
        for i, marker in enumerate(markers):
            path = f"/timeline/{name}/{i}"
            at = check_fraction(marker["at"], f"{path}/at")
            if i == 0 and name in ("meter", "tempo") and at != 0:
                report(f"{path}/at", f"initial {name} must be at [0,1]")
            if newest and name == "meter" and i == 0 and "voices" in marker:
                report(f"{path}/voices", "the first meter must apply to all voices")
            if "groups" in marker and sum(map(int, marker["groups"])) != int(marker["numerator"]):
                report(f"{path}/groups", "groups must add up to the numerator")
            if (latest and name == "key_signature") or (newest and name == "meter"):
                # Several signatures may share a time if they concern different voices.
                scope = set(marker.get("voices", [None]))
                for voice in sorted(scope - voice_ids - {None}):
                    report(f"{path}/voices", f"undeclared voice {voice!r}")
                if previous is not None and at < previous:
                    report(f"{path}/at", f"{name} times must not decrease")
                # A meter for named voices may stand beside the general one and replaces it for them.
                if at == previous and (scope & covered if name == "meter" else (None in scope | covered or scope & covered)):
                    report(f"{path}/voices", ("two key signatures apply" if name == "key_signature" else "two meters apply") + " to one voice at the same time")
                covered = scope | covered if at == previous else scope
            elif previous is not None and at <= previous:
                report(f"{path}/at", f"{name} times must be strictly increasing (no duplicates)")
            previous = at
            if name == "tempo":
                check_fraction(marker["bpm"], f"{path}/bpm")
                check_fraction(marker["beat"], f"{path}/beat")
    if "end" in document["timeline"]:
        end = check_fraction(document["timeline"]["end"], "/timeline/end")
        last = max((_rational(e["at"]) + _rational(e["duration"]) for e in document["events"]), default=Fraction(0))
        starts = [_rational(m["at"]) for n in ("meter", "tempo", "key_signature") for m in document["timeline"].get(n, [])]
        if end < last:
            report("/timeline/end", "piece ends before its last event does")
        if end < max(starts):
            report("/timeline/end", "piece ends before its last timeline marker")
    return errors


@lru_cache(maxsize=None)
def _validator(path):
    schema = load_document(ROOT / path)
    ExactValidator.check_schema(schema)
    return ExactValidator(schema)


def extension_errors(document):
    """Check registered extensions of a valid document. Unknown ones stay opaque.

    These errors never make the core invalid: a reader may drop the extension.
    """
    errors = []
    events = {e["id"]: e for e in document["events"]}
    sounding = {i for i, e in events.items() if e.get("kind") != "rest"}
    voices = {v["id"] for v in document.get("voices", [])}
    for name in REGISTERED:
        body = document.get("extensions", {}).get(name)
        if body is None:
            continue
        base = "/extensions/" + name.replace("/", "~1")
        found = [f"{base}{_pointer(e.absolute_path)}: {e.message}" for e in _validator(f"extensions/{name}/schema.json").iter_errors(body)]
        if found:
            errors += found
            continue

        def refer(identifier, known, path, what):
            if identifier not in known:
                errors.append(f"{base}{path}: no such {what} {identifier!r}")

        def reduced(value, path):
            if gcd(*map(int, value)) != 1:
                errors.append(f"{base}{path}: fraction must be reduced (including zero as [0,1])")

        for identifier in body.get("events", {}):
            refer(identifier, events if name == "omc.analysis/0.1" else sounding, "/events", "event" if name == "omc.analysis/0.1" else "sounding event")
        if name == "omc.instruments/0.1":
            known = load_document(ROOT / "extensions/omc.instruments/0.1/instruments.json")["instruments"]
            for voice, entry in body["voices"].items():
                refer(voice, voices, "/voices", "voice")
                if entry["instrument"] == "other":
                    if "description" not in entry:
                        errors.append(f"{base}/voices/{voice}: instrument 'other' needs a description")
                elif entry["instrument"] not in known:
                    errors.append(f"{base}/voices/{voice}: unknown instrument {entry['instrument']!r}; use 'other' with a description")
        if name in ("omc.inflection/0.1", "omc.inflection/0.2"):
            for identifier, points in body.get("levels", {}).items():
                refer(identifier, sounding, "/levels", "sounding event")
                for i, point in enumerate(points):
                    reduced(point["at"], f"/levels/{identifier}/{i}/at")
                    reduced(point["add"], f"/levels/{identifier}/{i}/add")
                    if abs(_rational(point["add"])) > 127:
                        errors.append(f"{base}/levels/{identifier}/{i}/add: must lie between -127 and 127")
                    if i and _rational(point["at"]) <= _rational(points[i - 1]["at"]):
                        errors.append(f"{base}/levels/{identifier}/{i}/at: points must move forward in time")
                if identifier in sounding and _rational(points[-1]["at"]) > _rational(events[identifier]["duration"]):
                    errors.append(f"{base}/levels/{identifier}: the curve runs past the end of its event")
        if name == "omc.feel/0.1":
            taken = {}
            for i, span in enumerate(body.get("swing", [])):
                for side in ("from", "to", "unit", "ratio"):
                    reduced(span[side], f"/swing/{i}/{side}")
                start, stop, pair = _rational(span["from"]), _rational(span["to"]), 2 * _rational(span["unit"])
                if start >= stop:
                    errors.append(f"{base}/swing/{i}: must end after it starts")
                elif ((stop - start) / pair).denominator != 1:
                    errors.append(f"{base}/swing/{i}: its length must be a whole number of pairs of the unit")
                for voice in span.get("voices", []):
                    refer(voice, voices, f"/swing/{i}/voices", "voice")
                # A swing for all voices also meets every swing for one voice.
                scope = set(span["voices"]) if "voices" in span else None
                if any(start < b and a < stop and (scope is None or other is None or scope & other) for a, b, other in taken.setdefault("spans", [])):
                    errors.append(f"{base}/swing/{i}: overlaps another for the same voice")
                taken["spans"].append((start, stop, scope))
        if name == "omc.form/0.1":
            known, taken = {}, {}
            for i, span in enumerate(body["spans"]):
                path = f"/spans/{i}"
                for side in ("from", "to"):
                    reduced(span[side], f"{path}/{side}")
                start, stop = _rational(span["from"]), _rational(span["to"])
                if start >= stop:
                    errors.append(f"{base}{path}: must end after it starts")
                if span["id"] in known:
                    errors.append(f"{base}{path}/id: duplicate span id {span['id']!r}")
                if "varied" in span and "returns" not in span:
                    errors.append(f"{base}{path}/varied: only a span that returns can be varied")
                if "returns" in span:
                    earlier = known.get(span["returns"])
                    if earlier is None or earlier["kind"] != span["kind"] or _rational(earlier["from"]) >= start:
                        errors.append(f"{base}{path}/returns: must name a span of the same kind that is listed before this one and starts earlier")
                for voice in span.get("voices", [None]):
                    if voice is not None:
                        refer(voice, voices, f"{path}/voices", "voice")
                    if any(start < b and a < stop for a, b in taken.setdefault((span["kind"], voice), [])):
                        errors.append(f"{base}{path}: overlaps another {span['kind']} with the same voices")
                    taken[span["kind"], voice].append((start, stop))
                known.setdefault(span["id"], span)
        if name == "omc.open/0.1":
            known, taken = set(), {}
            for i, passage in enumerate(body["passages"]):
                path = f"/passages/{i}"
                for side in ("from", "to"):
                    reduced(passage[side], f"{path}/{side}")
                start, stop = _rational(passage["from"]), _rational(passage["to"])
                if start >= stop:
                    errors.append(f"{base}{path}: must end after it starts")
                if passage["id"] in known:
                    errors.append(f"{base}{path}/id: duplicate passage id {passage['id']!r}")
                known.add(passage["id"])
                if "sounds" in passage and {"scale", "lowest", "highest"} & set(passage):
                    errors.append(f"{base}{path}: a passage of unpitched sounds has no scale or range")
                if "scale" in passage and passage["scale"] not in document.get("scales", {}):
                    errors.append(f"{base}{path}/scale: the document declares no such scale")
                for side in ("lowest", "highest"):
                    if "alter" in passage.get(side, {}):
                        reduced(passage[side]["alter"], f"{path}/{side}/alter")
                        if abs(_rational(passage[side]["alter"])) > MAX_ALTER:
                            errors.append(f"{base}{path}/{side}/alter: alteration must be within {MAX_ALTER} semitones of the letter")
                for voice in passage["voices"]:
                    refer(voice, voices, f"{path}/voices", "voice")
                    if any(start < b and a < stop for a, b in taken.setdefault(voice, [])):
                        errors.append(f"{base}{path}: overlaps another passage for voice {voice!r}")
                    taken[voice].append((start, stop))
                written = [e["id"] for e in document["events"] if e.get("voice") in passage["voices"]
                           and _rational(e["at"]) < stop and start < _rational(e["at"]) + _rational(e["duration"])]
                if written:
                    errors.append(f"{base}{path}: event {written[0]!r} is written inside the passage for a voice that is to invent it")
        if name in ("omc.inflection/0.1", "omc.inflection/0.2"):
            pitched = {k for k in sounding if "pitch" in events[k]}
            gliding = {g["from"] for g in document.get("extensions", {}).get("omc.expression/0.1", {}).get("glides", []) if isinstance(g, dict)}
            for identifier, points in body.get("curves", {}).items():
                refer(identifier, pitched, "/curves", "pitched event")
                for i, point in enumerate(points):
                    reduced(point["at"], f"/curves/{identifier}/{i}/at")
                    reduced(point["cents"], f"/curves/{identifier}/{i}/cents")
                    if i and _rational(point["at"]) <= _rational(points[i - 1]["at"]):
                        errors.append(f"{base}/curves/{identifier}/{i}/at: points must move forward in time")
                if identifier in pitched and _rational(points[-1]["at"]) > _rational(events[identifier]["duration"]):
                    errors.append(f"{base}/curves/{identifier}: the curve runs past the end of its event")
                if identifier in gliding:
                    errors.append(f"{base}/curves/{identifier}: the event already has a glide in omc.expression/0.1")
            for identifier, wave in body.get("vibrato", {}).items():
                refer(identifier, pitched, "/vibrato", "pitched event")
                for side in ("rate", "depth", "from"):
                    if side in wave:
                        reduced(wave[side], f"/vibrato/{identifier}/{side}")
                if identifier in pitched and "from" in wave and _rational(wave["from"]) >= _rational(events[identifier]["duration"]):
                    errors.append(f"{base}/vibrato/{identifier}/from: must lie inside its event")
        if name == "omc.strokes/0.1":
            listed = load_document(ROOT / "extensions/omc.instruments/0.1/instruments.json")["sounds"]
            shared = load_document(ROOT / "extensions/omc.strokes/0.1/vocabulary.json")["sounds"]
            for sound, entry in body["sounds"].items():
                if sound in listed or sound in shared:
                    errors.append(f"{base}/sounds/{sound}: this name is already defined in the shared lists")
                for part in entry.get("of", []):
                    if part == sound or (part not in body["sounds"] and part not in listed and part not in shared):
                        errors.append(f"{base}/sounds/{sound}/of: no such sound {part!r}")
        if name == "omc.tuning/0.2":
            if "octave" in body:
                reduced(body["octave"], "/octave")
            if "alter" in body.get("reference", {}):
                reduced(body["reference"]["alter"], "/reference/alter")
            declared = document.get("scales", {})
            for scale, entry in body.get("scales", {}).items():
                path = f"/scales/{scale}"
                for side in ("hz", "alter"):
                    if side in entry["tonic"]:
                        reduced(entry["tonic"][side], f"{path}/tonic/{side}")
                period = _rational(entry.get("period", [1200, 1]))
                if "period" in entry:
                    reduced(entry["period"], f"{path}/period")
                if scale not in declared:
                    errors.append(f"{base}{path}: the document declares no such scale")
                    continue
                order = declared[scale]["degrees"]
                if set(order) != set(entry["degrees"]):
                    errors.append(f"{base}{path}/degrees: must give cents for exactly the degrees the scale declares")
                    continue
                last = None
                for degree in order:
                    reduced(entry["degrees"][degree], f"{path}/degrees/{degree}")
                    cents = _rational(entry["degrees"][degree])
                    if cents >= period or (last is not None and cents <= last):
                        errors.append(f"{base}{path}/degrees/{degree}: cents must rise in the declared order and stay below the period")
                    last = cents
        if name in ("omc.tuning/0.1", "omc.tuning/0.2"):
            if "reference" in body:
                reduced(body["reference"]["hz"], "/reference/hz")
            seen = set()
            for i, offset in enumerate(body.get("offsets", [])):
                reduced(offset["cents"], f"/offsets/{i}/cents")
                if "alter" in offset:
                    reduced(offset["alter"], f"/offsets/{i}/alter")
                for voice in offset.get("voices", [None]):
                    if voice is not None:
                        refer(voice, voices, f"/offsets/{i}/voices", "voice")
                    key = (offset["step"], _rational(offset.get("alter", [0, 1])), voice)
                    if key in seen:
                        errors.append(f"{base}/offsets/{i}: a second offset for the same pitch and voice")
                    seen.add(key)
        if name == "omc.expression/0.1":
            for kind in ("swells", "tempo_ramps", "pedal"):
                spans = {}
                for i, span in enumerate(body.get(kind, [])):
                    for side in ("from", "to"):
                        reduced(span[side], f"/{kind}/{i}/{side}")
                    for side in ("bpm", "beat"):
                        if side in span:
                            reduced(span[side], f"/{kind}/{i}/{side}")
                    start, stop = _rational(span["from"]), _rational(span["to"])
                    if start >= stop:
                        errors.append(f"{base}/{kind}/{i}: must end after it starts")
                    for voice in span.get("voices", sorted(voices) or [None]) if kind != "tempo_ramps" else [None]:
                        if voice is not None:
                            refer(voice, voices, f"/{kind}/{i}/voices", "voice")
                        if any(start < b and a < stop for a, b in spans.setdefault(voice, [])):
                            errors.append(f"{base}/{kind}/{i}: overlaps another for the same voice")
                        spans[voice].append((start, stop))
                    if kind == "tempo_ramps" and any(start < _rational(m["at"]) < stop for m in document["timeline"]["tempo"]):
                        errors.append(f"{base}/{kind}/{i}: a tempo marker lies inside the ramp")
            for identifier in body.get("techniques", {}):
                refer(identifier, sounding, "/techniques", "sounding event")
            for i, glide in enumerate(body.get("glides", [])):
                for side in ("from", "to"):
                    refer(glide[side], {k for k in sounding if "pitch" in events[k]}, f"/glides/{i}/{side}", "pitched event")
        for i, reading in enumerate(body.get("readings", [])):
            for identifier in reading.get("events", {}):
                refer(identifier, events, f"/readings/{i}/events", "event")
        if name == "omc.provenance/0.1" and document["spec"] in MODERN:
            from omc_canonical import content_hash
            if body["steps"][-1]["result"] != content_hash(document):
                errors.append(f"{base}/steps/{len(body['steps']) - 1}/result: does not match the document; the core changed after this step was recorded")
        if name == "omc.grace/0.1":
            used = set()
            for i, group in enumerate(body["groups"]):
                path = f"/groups/{i}"
                if "before" in group:
                    refer(group["before"], sounding, path + "/before", "sounding event")
                    if group["before"] in used:
                        errors.append(f"{base}{path}/before: event already has a grace group")
                    used.add(group["before"])
                if "voice" in group:
                    refer(group["voice"], voices, path + "/voice", "voice")
                if "at" in group:
                    reduced(group["at"], path + "/at")
                for j, item in enumerate(group["notes"]):
                    for k, pitch in enumerate(item["pitches"]):
                        if "alter" in pitch:
                            reduced(pitch["alter"], f"{path}/notes/{j}/pitches/{k}/alter")
                            if abs(_rational(pitch["alter"])) > MAX_ALTER:
                                errors.append(f"{base}{path}/notes/{j}/pitches/{k}/alter: alteration must be within {MAX_ALTER} semitones of the letter")
        if name == "omc.notation/0.1":
            for i, slur in enumerate(body.get("slurs", [])):
                for side in ("from", "to"):
                    refer(slur[side], sounding, f"/slurs/{i}/{side}", "sounding event")
                if {slur["from"], slur["to"]} <= sounding and _rational(events[slur["from"]]["at"]) >= _rational(events[slur["to"]]["at"]):
                    errors.append(f"{base}/slurs/{i}: a slur must end on a later event")
            for i, mark in enumerate(body.get("dynamics", [])):
                reduced(mark["at"], f"/dynamics/{i}/at")
                for voice in mark.get("voices", []):
                    refer(voice, voices, f"/dynamics/{i}/voices", "voice")
    return errors


def validate_document(document, schema=None):
    """Return conformance errors; an empty list means the document is valid."""
    if schema is None:
        spec = document.get("spec") if isinstance(document, dict) else None
        version = VERSIONS.get(spec if isinstance(spec, str) else None, "0.6")
        validator = _validator(f"schema/{version}/schema.json")
    else:
        ExactValidator.check_schema(schema)
        validator = ExactValidator(schema)
    errors = [
        f"{_pointer(error.absolute_path)}: {error.message}"
        for error in validator.iter_errors(document)
    ]
    if errors:
        return errors
    return semantic_errors(document)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="OMC JSON file(s)")
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        try:
            document = load_document(path)
            errors = validate_document(document)
        except (OSError, ValueError, ArithmeticError, RecursionError) as error:
            errors = [str(error)]
        if errors:
            failed = True
            print(f"{path}: INVALID", file=sys.stderr)
            for error in errors:
                print(f"  {error}", file=sys.stderr)
        else:
            problems = extension_errors(document)
            print(f"{path}: VALID (OMC {VERSIONS[document['spec']]})" + (", but with extension errors" if problems else ""))
            for problem in problems:
                failed = True
                print(f"  {problem}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
