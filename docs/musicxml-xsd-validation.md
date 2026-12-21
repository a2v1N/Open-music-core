# Independent MusicXML 4.0 validation — stage 1

The first post-interchange verification milestone checks MusicXML files using
an external XML Schema validator (lxml/libxml2) and the official
[MusicXML 4.0 release](https://github.com/w3c-cg/musicxml/releases/tag/v4.0),
not the OMC writer's own parser.

The official `musicxml.xsd`, `xml.xsd` and `xlink.xsd` are individually pinned
by SHA-256 in `tests/musicxml_xsd_suite.py`. Only their known schema imports
are resolved locally. Score parsing disables entity expansion, external DTD
loading and networking; schema integrity is checked before use. The schema
files themselves are retrieved from their official release rather than
redistributed in this repository.

## Reproduce

```sh
python -m pip install -r requirements.txt -r requirements-xsd-test.txt
python tests/musicxml_xsd_suite.py --schema-dir /tmp/musicxml-v4.0 --fetch
python tests/musicxml_xsd_suite.py --schema-dir /tmp/musicxml-v4.0
python -m unittest discover -s tests -p 'test_*.py' -v
```

The first invocation downloads any absent official files; subsequent invocations
can validate entirely offline. A missing, altered or mismatched schema fails
the gate. The conformance workflow runs this independently on the exact checked-out
source revision in both Python matrix jobs. lxml is a test-only dependency.

## Coverage and initial local results

| Group | Expected | Result |
| --- | ---: | --- |
| Recreated existing successful exporter cases | 8 | 8 accepted |
| Deterministic, synthetic OMC scores | 100 | 100 accepted |
| Historical reviewer MusicXML files | 2 | 2 accepted |
| Actual CLI conversion output | 1 | 1 accepted |
| Intentionally malformed negative controls | 3 | 3 rejected |

The 100 synthetic cases (fixed seed 20261221) exercise melody, rational tuplets,
finite decimal microtones including half-semitone flats, polyphony, bar-spanning
ties/rests, unpitched percussion, timeline changes, different meters, sparse
scores and mixed cases with Unicode names. They are generated test cases, **not
100 independently authored real songs**. The 108 in-process exports additionally
check that a scoped OMC re-import preserves every sounding event's exact rational
onset, duration, written pitch or unpitched sound and total explicit rest
duration. This check is complementary to XSD validation; the round-trip importer
is still the OMC implementation, not an independent music engine.

The three negative controls remove the required part list, substitute an invalid
pitch step and make a note duration negative. They establish that the external
validator actually rejects invalid structure. No output XSD failures were
observed in this suite; the existing exporter did not require a repair for these
cases. All 58 pre-existing conformance/interchange methods remain in place.

## Boundaries

This milestone checks MusicXML 4.0 structural conformance for the exercised
subset. It does not certify every possible input, score engraving, rendered
audio, full MusicXML import conformance, compatibility with a commercial
notation editor, or all performance semantics. The reference profile still
rejects unsupported features and emits explicit loss reports. The subsequent [independent reader milestone](independent-reader-validation.md)
adds Music21/Mido and selected public-domain repertory checks; broader editor
import/export and repertoire coverage remain future work. No version bump or new
core fields are required by this XSD-only gate.
