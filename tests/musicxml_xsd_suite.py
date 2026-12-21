"""Independent MusicXML 4.0 XSD gate. No changes to OMC core conformance.

Usage:
  python tests/musicxml_xsd_suite.py --schema-dir PATH
  python tests/musicxml_xsd_suite.py --schema-dir PATH --fetch

Requires lxml (test-only). The schema files are retrieved from the official
MusicXML v4.0 release and checked against fixed SHA-256 digests. The validator
resolves the two known XSD imports locally and never accesses the network when
parsing scores or schemas.
"""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import urllib.request

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from omc_validate import load_document, validate_document
from omc_interop.musicxml import export_musicxml, import_musicxml
from test_interchange import note, rest, drum, score

BASE = "https://raw.githubusercontent.com/w3c-cg/musicxml/v4.0/schema/"
DIGESTS = {
    "musicxml.xsd": "bfe37ed25a9ec00e6f2591d53df260b84efe12aed209ba3ac0a76f9287665a99",
    "xml.xsd": "616a3077df5cfc954ac74a75abe9697b95eef7a85dbe09367d995a483e840eb5",
    "xlink.xsd": "6e601f8eeb41618b50e4c7f944dff754e57ea43b602755470dda24c9c2f6df92",
}
MAX_SCHEMA_BYTES = 1_000_000


def verify_schema_files(directory, fetch=False):
    directory = directory.resolve()
    if fetch:
        directory.mkdir(parents=True, exist_ok=True)
    for name, digest in DIGESTS.items():
        path = directory / name
        if fetch and not path.exists():
            with urllib.request.urlopen(BASE + name, timeout=45) as response:
                data = response.read(MAX_SCHEMA_BYTES + 1)
            if len(data) > MAX_SCHEMA_BYTES or hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Downloaded schema digest mismatch: {name}")
            path.write_bytes(data)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Official schema digest mismatch: {name}")
    return directory


class MusicXMLResolver(etree.Resolver):
    def __init__(self, directory):
        super().__init__()
        self.directory = directory

    def resolve(self, url, public_id, context):
        for name in ("xml.xsd", "xlink.xsd"):
            if url == "http://www.musicxml.org/xsd/" + name:
                return self.resolve_filename(str(self.directory / name), context)
        # The main document is opened explicitly from bytes, so any other
        # external resource is unexpected. No arbitrary file or URL lookup.
        raise OSError(f"Unexpected external schema resource: {url}")


def make_validator(directory):
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
    parser.resolvers.add(MusicXMLResolver(directory))
    root = etree.fromstring((directory / "musicxml.xsd").read_bytes(), parser)
    return etree.XMLSchema(root)


def parse_score(data):
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
    return etree.fromstring(data, parser)


def validate_xml(data, validator, label):
    root = parse_score(data)
    if not validator.validate(root):
        errors = "; ".join(f"line {e.line}: {e.message}" for e in validator.error_log)
        raise AssertionError(f"{label}: {errors}")


def pair(q):
    q = Fraction(q)
    return [q.numerator, q.denominator]


def regression_cases():
    """The existing successful-export scenarios, explicitly exercised with XSD."""
    d = load_document(ROOT / "examples/example-phrase-0.4.omc.json")
    yield "original-example", d
    yield "microtone-septuplet", score([note("a", duration=(1, 7), step="E", alter=(-1, 2)),
                                       note("b", at=(1, 7), duration=(2, 7), step="D", alter=(-1, 1))])
    yield "tie-polyphony", score([note("tie", at=(3, 1), duration=(6, 1), step="D"),
                                  note("overlap", at=(4, 1), duration=(2, 1), step="G")])
    yield "rest-and-percussion", score([rest(duration=(2, 1)), note(at=(2, 1)),
                                      drum("d", at=(1, 1), sound="snare", voice="v2")],
                                     [{"id": "v1"}, {"id": "v2"}])
    yield "split-rest", score([rest(at=(3, 1), duration=(3, 1))])
    d = score([note(duration=(7, 1))])
    d["timeline"]["tempo"].append(dict(at=[3, 2], bpm=[80, 1], beat=[3, 2]))
    d["timeline"]["key_signature"] = [dict(at=[2, 1], fifths=-2, mode="minor")]
    d["timeline"]["meter"].append(dict(at=[4, 1], numerator=3, denominator=4))
    yield "interior-timeline", d
    yield "empty", score([])
    from decimal import Decimal
    d = score([note(octave=Decimal("4.0"))])
    d["timeline"]["meter"][0].update(numerator=Decimal("4.0"), denominator=Decimal("4.0"))
    d["timeline"]["key_signature"] = [dict(at=[0, 1], fifths=Decimal("-2.0"), mode="minor")]
    yield "integral-decimal", d


def generated_cases():
    """100 distinct original/empty test scores across 10 feature families.

    Generated music is synthetic coverage, not a real-world repertoire corpus.
    A fixed seed makes failures exactly reproducible.
    """
    rng = random.Random(20261221)
    families = ("melody", "tuplets", "microtones", "polyphony", "ties-rests",
                "percussion", "timeline", "meters", "sparse", "mixed")
    for family in families:
        for variant in range(10):
            count = 3 + variant
            nvoices = 1 + (variant % 3 if family in ("polyphony", "mixed", "percussion", "sparse") else 0)
            voices = [{"id": f"v{j+1}", "instrument_hint": f"Voice {j+1}"} for j in range(nvoices)]
            events = []
            grid = (3, 5, 7, 11)[variant % 4] if family in ("tuplets", "mixed") else (1, 2, 4)[variant % 3]
            for i in range(count):
                vid = voices[i % nvoices]["id"]
                start = Fraction(i, grid)
                dur = Fraction(1 + rng.randrange(3), grid)
                if family == "polyphony":
                    start = Fraction(i // 2, 2)
                    dur = Fraction(2)
                elif family == "ties-rests":
                    start = Fraction(3 + i * 3)
                    dur = Fraction(5 + i % 3)
                elif family == "sparse":
                    start = Fraction(i * 8 + variant, 2)
                p = pair(start)
                length = pair(dur)
                if family in ("ties-rests", "sparse", "mixed") and i % 4 == 1:
                    e = rest(f"e{i}", at=p, duration=length, voice=vid)
                elif family in ("percussion", "mixed") and i % 3 == 0:
                    e = drum(f"e{i}", at=p, duration=length, sound=f"Percussion {i % 2}", voice=vid)
                else:
                    alteration = (-1, 2) if family == "microtones" and i % 2 == 0 else (
                        (1, 4) if family == "microtones" else (rng.choice((-1, 0, 1)), 1))
                    e = note(f"e{i}", at=p, duration=length, step=rng.choice("CDEFGAB"),
                             octave=variant % 10, alter=alteration, voice=vid)
                events.append(e)
            if family == "sparse" and variant == 0:
                events = []
            d = score(events, voices)
            d["id"] = f"xsd-{family}-{variant:02d}"
            if family == "meters":
                d["timeline"]["meter"][0].update(numerator=2+variant, denominator=(2, 4, 8, 16)[variant%4])
            if family in ("timeline", "mixed"):
                d["timeline"]["meter"].append(dict(at=[3, 2], numerator=7, denominator=8))
                d["timeline"]["key_signature"] = [dict(at=[1, 2], fifths=(variant % 15)-7)]
                d["timeline"]["tempo"].append(dict(at=[5, 4], bpm=[271, 3], beat=[1, 1]))
            if family == "mixed":
                d["id"] += " — موسیقی"
                d["voices"][0]["instrument_hint"] = "تار & سنتور"
            yield d["id"], d


def sounding_signature(doc):
    """Meaning check separate from XSD: compare exact event spans/pitches.

    Rest identity and voice rearrangement are documented normalisations, so
    these checks compare all sounding events and total rest duration separately.
    """
    counts = Counter()
    rest_time = Fraction()
    for event in doc["events"]:
        duration = Fraction(*map(int, event["duration"]))
        at = Fraction(*map(int, event["at"]))
        if "pitch" in event:
            p = event["pitch"]
            payload = ("pitch", p["step"], int(p["octave"]), Fraction(*map(int, p.get("alter", [0, 1]))))
        elif "unpitched" in event:
            payload = ("unpitched", event["unpitched"]["sound"])
        else:
            rest_time += duration
            continue
        counts[(at, duration, payload)] += 1
    return counts, rest_time


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--schema-dir", required=True, type=Path)
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args()
    schema_dir = verify_schema_files(args.schema_dir, args.fetch)
    schema = make_validator(schema_dir)
    print("Verified official MusicXML 4.0 XSD files (SHA-256); offline validation enabled.")
    failures = []
    counts = Counter()
    for group, cases in (("regression", regression_cases()), ("generated", generated_cases())):
        for label, doc in cases:
            try:
                errors = validate_document(doc)
                if errors:
                    raise AssertionError(f"Invalid OMC fixture: {errors}")
                xml, report = export_musicxml(doc)
                validate_xml(xml, schema, label)
                result, _ = import_musicxml(xml)
                if sounding_signature(result) != sounding_signature(doc):
                    raise AssertionError("Supported sounding event spans/pitches or total explicit rest duration changed")
                counts[group] += 1
            except Exception as e:
                failures.append((label, str(e)))
    try:
        doc = score([note("a"), note("b", at=(1, 1))])
        pitches = lambda *steps: [dict(step=s, octave=5) for s in steps]
        doc["extensions"] = {"omc.grace/0.1": {"groups": [
            dict(before="a", notes=[dict(pitches=pitches("D"), slash=True, type="eighth")]),
            dict(before="b", notes=[dict(pitches=pitches("E", "G"), type="16th"), dict(pitches=pitches("F"))])]},
            "omc.notation/0.1": {"slurs": [{"from": "a", "to": "b"}], "dynamics": [dict(at=[1, 2], mark="sfz")],
                                 "events": {"a": dict(articulations=["tenuto"], fermata=True, lyrics=[dict(verse="1", text="la", syllabic="single")])}}}
        doc["spec"] = "open-music-core/0.5"
        doc["metadata"] = dict(title="T", creators=[dict(name="N", role="composer")], rights="R", source="S")
        doc["timeline"]["meter"].append(dict(at=[1, 1], numerator=4, denominator=4))
        doc["timeline"]["key_signature"] = [dict(at=[3, 2], fifths=1)]
        xml, _ = export_musicxml(doc)
        validate_xml(xml, schema, "grace-notes")
        counts["grace"] += 1
    except Exception as e:
        failures.append(("grace-notes", str(e)))
    for name in ("example-phrase.musicxml", "koron.musicxml"):
        path = ROOT / "tests" / "claude-review" / "out" / name
        try:
            validate_xml(path.read_bytes(), schema, name)
            counts["historical"] += 1
        except Exception as e:
            failures.append((name, str(e)))
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "cli.musicxml"
        try:
            subprocess.run([sys.executable, str(ROOT / "omc_convert.py"), "musicxml-export",
                            str(ROOT / "examples/example-phrase-0.4.omc.json"), str(output)],
                           capture_output=True, check=True)
            validate_xml(output.read_bytes(), schema, "CLI")
            counts["cli"] += 1
            # Deliberately break three different XSD constraints. These are
            # negative controls of the independent validator, not OMC failures.
            for label, modify in (
                ("missing-part-list", lambda x: x.remove(x.find("part-list"))),
                ("invalid-pitch-step", lambda x: setattr(x.find(".//pitch/step"), "text", "H")),
                ("negative-duration", lambda x: setattr(x.find(".//note/duration"), "text", "-1")),
            ):
                root = parse_score(output.read_bytes())
                modify(root)
                if schema.validate(root):
                    failures.append((label, "XSD incorrectly accepted invalid control"))
                else:
                    counts["negative-controls"] += 1
        except Exception as e:
            failures.append(("CLI", str(e)))
    print(f"XSD + scoped round-trip: {counts['regression']}/8 existing exporter cases; "
          f"{counts['generated']}/100 generated cases.")
    print(f"XSD only: {counts['historical']}/2 historical fixtures; {counts['cli']}/1 CLI output; {counts['grace']}/1 grace notes.")
    print(f"XSD negative controls correctly rejected: {counts['negative-controls']}/3.")
    for label, detail in failures:
        print(f"FAIL {label}: {detail}", file=sys.stderr)
    expected = {"regression": 8, "generated": 100, "historical": 2, "cli": 1, "grace": 1, "negative-controls": 3}
    if failures or dict(counts) != expected:
        print(f"Independent MusicXML gate FAILED ({len(failures)} failures).", file=sys.stderr)
        return 1
    print("PASS: 112 valid MusicXML documents accepted and 3 invalid controls rejected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
