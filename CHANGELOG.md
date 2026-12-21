# Changelog

## Unreleased — reference interchange profile 0.3 and agent benchmark

- MusicXML import writes out repeats and numbered endings, and rejects unclear
  ones. Written da capo/dal segno text is now rejected instead of ignored.
- Keep grace notes in the optional `omc.grace/0.1` extension, in both directions.
  Cue notes keep their time but are not sounded.
- Accept parts that label the mode differently under the same key signature.
- Together: 484 of 585 real scores import, up from 193. See `tests/corpus_import_survey.py`.
- Add `benchmark/`, a paired test of whether language models read OMC better
  than ABC or MusicXML. First results: OMC 120/120, MusicXML 120/120, ABC 113/120.
- Add a harder benchmark of writing and editing whole scores (`benchmark/edit.py`).
- No changes to any core schema or historical example.

## Unreleased — licensing

- License the specification, schemas, examples and documentation under CC BY 4.0,
  and the software under Apache License 2.0. This replaces the non-commercial
  licence of 21 December 2026; commercial use no longer needs permission.
- Add a name policy (TRADEMARK.md). Earlier MIT grants are unaffected.
- No changes to any schema, example or converter.

## Unreleased — reference interchange profile 0.2

- Independently compare pitches, event spans, visible rests, tempo, meter, key,
  and supported MIDI velocity with pinned Music21 and Mido readers: 244 compatible
  cases and 12 explicitly expected rejections.
- Fix shortened sparse MusicXML measures and unstable voice lanes by exporting
  reserved, invisible spacing rests; the importer treats only labelled spacers
  as gaps. Preserve actual explicit rests.
- Infer positive, consistently shorter aligned measure spans with an explicit
  notice, even if an external writer omitted the partial-measure flag.
- Document Music21's rejection of 0.25-semitone alterations without changing
  those valid MusicXML pitches. Keep OMC core 0.4 unchanged; profile 0.2 sidecars
  identify the revised mapping rules.

## Reference interchange profile 0.1

- Add bidirectional OMC 0.4 / SMF MIDI and MusicXML conversion with explicit JSON compatibility reports.
- Preserve exact rational event timing within target grids; reject unsupported cases without silent pitch or time rounding.
- Add interoperability tests and document the optional MIDI velocity extension, normalisations, inferences and limitations.
- Add an independent, checksum-pinned MusicXML 4.0 XSD test gate: 111 accepted documents and three invalid controls, including 100 generated scores. No third-party schema binaries added to the repository.
- No changes to any core schema or historical example.

## 0.4 — conformance revision (draft)

The published 0.2 and 0.3 schemas and example documents are unchanged. 0.4 resolves the nine reported 0.3 validation gaps and adds a reference validator, executable regression tests, and CI.

| 0.3 gap | 0.4 enforcement |
| --- | --- |
| Rest with pitch | Schema rejects contradictory event kind/payload. |
| Unpitched event with pitch | Schema rejects contradictory event kind/payload. |
| Untyped event with no payload | Schema requires a valid event variant (explicit kind for rests). |
| Duplicate event IDs | Semantic validator rejects duplicate IDs. |
| Undeclared event voice | Semantic validator requires referenced voices to exist. |
| Unreduced rational time | Semantic validator requires reduced core fractions. |
| No initial tempo | Semantic validator requires tempo and meter to start at zero. |
| Duplicate tempo positions | Semantic validator requires strictly increasing timeline positions. |
| Conflicting derived pitch source | Schema rejects undeclared core fields, including MIDI and frequency inside pitch. |

Additional coverage: duplicate voice IDs, invalid rational signs and denominator, key-signature/meter ordering, microtones, tuplets, overlaps, unknown extensions, strict JSON parsing, and the unchanged historical examples. The schema and semantic rules are complementary; JSON Schema alone is not sufficient for conformance.

Migration: a conforming 0.3 document may only need the spec identifier updated; validate the copy against 0.4. Invalid or ambiguous musical meaning must be resolved deliberately. See [migration rules](schema/0.4/README.md#migrating-from-03).

Not part of this revision: full tuning systems, canonical serialization or hashing, extension registry, production converters, AI-agent benchmarks or a stable 1.0 standard.
