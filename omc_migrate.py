"""Move an Open Music Core 0.3, 0.4 or 0.5 document to 0.6.

Run: python omc_migrate.py OLD NEW
Only the spec identifier changes. If the result is not valid 0.6, nothing is
written and every problem is listed: repairing music is left to a person.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from omc_validate import CURRENT, extension_errors, load_document, validate_document

OLD = ("open-music-core/0.3", "open-music-core/0.4", "open-music-core/0.5")


def migrate(document):
    if not isinstance(document, dict) or document.get("spec") not in OLD:
        raise ValueError(f"expected a document with spec {', '.join(OLD)}")
    result = dict(document, spec=CURRENT)
    # The content hash covers the version, so an old record of steps no longer matches.
    steps = result.get("extensions", {}).get("omc.provenance/0.1")
    if steps and document["spec"] == "open-music-core/0.5":
        from omc_exchange import sign
        result = sign(result, "omc_migrate.py", "translated", note="migrated from 0.5 to 0.6", kind="software")
    errors = validate_document(result)
    errors = errors or extension_errors(result)
    if errors:
        raise ValueError("not valid as 0.6:\n  " + "\n  ".join(errors))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError(f"refusing to overwrite {args.output}")
        text = json.dumps(migrate(load_document(args.source)), ensure_ascii=False, indent=2, default=number) + "\n"
        args.output.write_text(text, encoding="utf-8")
    except (OSError, ValueError, ArithmeticError, RecursionError) as error:
        print(f"{args.source}: {error}", file=sys.stderr)
        return 1
    print(f"{args.output}: written (OMC 0.6)")
    return 0


def number(value):
    """Decimals come from the exact JSON reader."""
    return int(value) if value == value.to_integral_value() else float(value)


if __name__ == "__main__":
    raise SystemExit(main())
