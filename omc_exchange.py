"""Record and compare steps when agents pass a document to each other.

  python omc_exchange.py sign FILE --by NAME --action ACTION [--version V] [--note TEXT]
  python omc_exchange.py diff OLD NEW

sign appends a step to omc.provenance/0.1 and writes the file back. The step
carries the content hash of the music, so the next agent can see whether the
music it received is the music that was sent. It is a checksum, not a signature:
it does not prove who wrote the step. diff lists what changed, by event id.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from omc_canonical import canonical_bytes, content_hash
from omc_migrate import number
from omc_validate import extension_errors, load_document, validate_document

PROVENANCE = "omc.provenance/0.1"
ACTIONS = ("created", "imported", "edited", "translated", "approved")


def sign(document, name, action, version=None, note=None, kind="agent", at=None):
    """Return a copy with one more step."""
    result = content_hash(document)
    extensions = dict(document.get("extensions", {}))
    steps = list(extensions.get(PROVENANCE, {}).get("steps", []))
    by = dict(name=name, kind=kind)
    if version:
        by["version"] = version
    step = dict(by=by, action=action, result=result)
    if at:
        step["at"] = at
    if steps:
        step["from"] = [steps[-1]["result"]]
    if note:
        step["note"] = note
    extensions[PROVENANCE] = dict(steps=steps + [step])
    signed = dict(document, extensions=extensions)
    problems = extension_errors(signed)
    if problems:
        raise ValueError("; ".join(problems))
    return signed


def diff(old, new):
    """Changes to the core as lines of text; an empty list means the same music."""
    a, b = json.loads(canonical_bytes(old)), json.loads(canonical_bytes(new))
    lines = []
    for field in ("id", "metadata", "timeline", "voices"):
        if a.get(field) != b.get(field):
            lines.append(f"{field}: {json.dumps(a.get(field), ensure_ascii=False)} -> {json.dumps(b.get(field), ensure_ascii=False)}")
    before, after = ({e["id"]: e for e in d["events"]} for d in (a, b))
    lines += [f"removed {i}" for i in before if i not in after]
    lines += [f"added {i}: {json.dumps(after[i], ensure_ascii=False)}" for i in after if i not in before]
    for i in before:
        if i in after and before[i] != after[i]:
            fields = [f for f in sorted(before[i].keys() | after[i].keys()) if before[i].get(f) != after[i].get(f)]
            lines.append(f"changed {i}: " + ", ".join(f"{f} {json.dumps(before[i].get(f))} -> {json.dumps(after[i].get(f))}" for f in fields))
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("sign")
    one.add_argument("file", type=Path)
    one.add_argument("--by", required=True)
    one.add_argument("--action", required=True, choices=ACTIONS)
    one.add_argument("--version")
    one.add_argument("--note")
    one.add_argument("--kind", choices=("agent", "human", "software"), default="agent")
    one.add_argument("--at", help="UTC time such as 2026-12-21T20:00:00Z")
    two = sub.add_parser("diff")
    two.add_argument("old", type=Path)
    two.add_argument("new", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "diff":
            lines = diff(load_document(args.old), load_document(args.new))
            print("\n".join(lines) if lines else "same music")
            return 0
        document = load_document(args.file)
        errors = validate_document(document)
        if errors:
            raise ValueError("; ".join(errors[:5]))
        signed = sign(document, args.by, args.action, args.version, args.note, args.kind, args.at)
        args.file.write_text(json.dumps(signed, ensure_ascii=False, indent=2, default=number) + "\n", encoding="utf-8")
        print(signed["extensions"][PROVENANCE]["steps"][-1]["result"])
        return 0
    except (OSError, ValueError, ArithmeticError, RecursionError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
