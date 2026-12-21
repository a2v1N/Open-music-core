"""Strict producer validation for draft Open Music Core 0.4.

Run: python omc_validate.py examples/example-phrase-0.4.omc.json
The JSON Schema checks shape; the semantic pass checks relationships and exact time.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from fractions import Fraction
from math import gcd
from pathlib import Path

from jsonschema import Draft202012Validator, validators

ROOT = Path(__file__).resolve().parent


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
        if "alter" in event.get("pitch", {}):
            check_fraction(event["pitch"]["alter"], f"{path}/pitch/alter")

    for name in ("meter", "tempo", "key_signature"):
        markers = document["timeline"].get(name, [])
        previous = None
        for i, marker in enumerate(markers):
            path = f"/timeline/{name}/{i}"
            at = check_fraction(marker["at"], f"{path}/at")
            if i == 0 and name in ("meter", "tempo") and at != 0:
                report(f"{path}/at", f"initial {name} must be at [0,1]")
            if previous is not None and at <= previous:
                report(f"{path}/at", f"{name} times must be strictly increasing (no duplicates)")
            previous = at
            if name == "tempo":
                check_fraction(marker["bpm"], f"{path}/bpm")
                check_fraction(marker["beat"], f"{path}/beat")
    return errors


def validate_document(document, schema=None):
    """Return conformance errors; an empty list means the document is valid."""
    if schema is None:
        schema = load_document(ROOT / "schema" / "0.4" / "schema.json")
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
    parser.add_argument("files", nargs="+", type=Path, help="OMC 0.4 JSON file(s)")
    args = parser.parse_args(argv)
    failed = False
    for path in args.files:
        try:
            errors = validate_document(load_document(path))
        except (OSError, ValueError, ArithmeticError, RecursionError) as error:
            errors = [str(error)]
        if errors:
            failed = True
            print(f"{path}: INVALID", file=sys.stderr)
            for error in errors:
                print(f"  {error}", file=sys.stderr)
        else:
            print(f"{path}: VALID (OMC 0.4)")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
