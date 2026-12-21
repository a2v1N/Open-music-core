"""Canonical form and content hash of an Open Music Core 0.6 or 0.5 document.

Run: python omc_canonical.py FILE [--hash]
Two documents with the same core content give the same bytes, whatever the order
of members and events, the whitespace, or the extensions. See SPEC.md section 8.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from omc_validate import MODERN, _rational, load_document, validate_document


def _plain(value):
    if isinstance(value, dict):
        # JavaScript and RFC 8785 order member names by UTF-16 code units.
        return {k: _plain(value[k]) for k in sorted(value, key=_utf16)}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value if isinstance(value, str) or value is None or isinstance(value, bool) else int(value)


def _utf16(text):
    return text.encode("utf-16-be", "surrogatepass")


def canonical_bytes(document):
    if document.get("spec") not in MODERN:
        raise ValueError(f"canonical form is defined for {' and '.join(MODERN)}")
    errors = validate_document(document)
    if errors:
        raise ValueError("invalid document: " + "; ".join(errors[:3]))
    core = {k: v for k, v in document.items() if k != "extensions"}
    order = {voice["id"]: i for i, voice in enumerate(core.get("voices", []))}
    for name in ("voices", "scales"):
        if not core.get(name):
            core.pop(name, None)
    events = []
    for event in core["events"]:
        event = dict(event, kind=event.get("kind", "note" if "pitch" in event else "unpitched"))
        if "pitch" in event:
            pitch = dict(event["pitch"])
            if "alter" in pitch and int(pitch["alter"][0]) == 0:
                del pitch["alter"]
            event["pitch"] = pitch
        events.append(event)
    core["events"] = sorted(events, key=lambda e: (_rational(e["at"]), order.get(e.get("voice"), len(order)), _utf16(e["id"])))
    timeline = dict(core["timeline"])
    for name in ("meter", "key_signature"):
        marks = [dict(m, voices=sorted(m["voices"], key=order.get)) if "voices" in m else m for m in timeline.pop(name, [])]
        if marks:
            timeline[name] = sorted(marks, key=lambda m: (_rational(m["at"]), order[m["voices"][0]] if "voices" in m else -1))
    core["timeline"] = timeline
    return json.dumps(_plain(core), ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def content_hash(document):
    return "sha256:" + hashlib.sha256(canonical_bytes(document)).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--hash", action="store_true", help="print the content hash instead of the canonical form")
    args = parser.parse_args(argv)
    try:
        document = load_document(args.file)
        if args.hash:
            print(content_hash(document))
        else:
            sys.stdout.buffer.write(canonical_bytes(document))
    except (OSError, ValueError, ArithmeticError, RecursionError, AttributeError) as error:
        print(f"{args.file}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
