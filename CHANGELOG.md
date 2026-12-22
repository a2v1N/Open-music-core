# Changelog

## 0.6 — no tradition is the default (draft)

- Core: a pitch may be a named degree of a declared scale instead of a letter. A meter
  may be free, may concern some voices only, and may group its beats. Every 0.5
  document becomes valid 0.6 by changing `spec`.
- Register `omc.tuning/0.2` (size of the octave, tuning of every scale),
  `omc.inflection/0.1` (curves of pitch and vibrato inside a note) and
  `omc.strokes/0.1` (what each drum stroke is, with a starter list of 23).
- Production profile 0.2: exact frequencies for stretched octaves and for degrees, and
  exact rules for curves and vibrato. An untuned scale is never guessed.
- Add `omc_code.py`, a text form that compiles to one document, and `omc_parts.py`,
  which writes a transposed page for each instrument and checks that it sounds as the score.
- MusicXML export writes degrees as the nearest letter with an exact alteration and
  free time as one long bar, and reports both. MIDI refuses what it would have to round.
- 59 conformance files for 0.6, eight scores with expected plans, and an example that
  joins a five-tone scale, a melody above a chosen tonic, free time, two meters and tabla strokes.
- [docs/foundations.md](docs/foundations.md) gives the history and reasons behind these rules.
- The Shur example tunes its koron about 60 cents flat, as measured in practice; it was 40.

### After the first cross-model test

- Add a [test any model can take](benchmark/crossmodel/README.md) from one page, with a checker.
- Record the [first round](benchmark/crossmodel/results/2026-12-21/README.md) with six systems.
- Clarify twelve places the systems found unclear. Curve and vibrato times in a
  performance plan now count from the start of each sound; accents belong to the start
  of a note only; the note that glides is the one named `from`.
- Define the shape of a performance plan, with a schema.

### The goal, written down

- Add [GOAL.md](GOAL.md): one score, the same music from every system; what "the same"
  means in numbers, what stays with the performer, and what the project is not.

### Production profile 0.3: the performer's share

- Register `omc.open/0.1`: passages a performer invents, with exact limits of time,
  scale, range and sounds. `omc_perform.py realised` checks a played document against them.
- Register `omc.feel/0.1`: swing, as an exact rule on written positions.
- Register `omc.inflection/0.2`: curves of level inside a note, beside pitch and vibrato.
- Register `omc.form/0.1`: sections and phrases as their maker states them, and returns.
- Define how level moves along a note, and the order of swing, tempo and fermatas.
- The text form gains these, a formal grammar, and 30 conformance texts. A described
  sound may contain spaces, as the guide already said.
- Fix: a curve on a note that follows a fermata no longer starts before the note.

## Earlier, before 0.6

- Add the [production profile](PRODUCTION.md): what a score needs so that any system can
  perform it alike, and exact rules for time, pitch and level.
- Register `omc.instruments/0.1` (107 instruments, 41 percussion sounds),
  `omc.tuning/0.1` and `omc.expression/0.1`.
- Add `omc_perform.py`, five scores with expected plans, and a complete ensemble example.
- MIDI export writes the named instruments and takes velocities from dynamic marks.

- MusicXML import writes out da capo, dal segno, fine and coda, and accepts a playing
  order with `--play` where the score has no single reading.
- Repair first endings without a start; accept chord notes written in another voice, and
  parts with different meters or tempos, each with a notice. 583 of 585 real scores import.

## 0.5 — a language for exchange between AI systems (draft)

- Add [SPEC.md](SPEC.md), a normative text with conformance classes.
- Add rules for exchange between agents, a canonical form and a content hash, with
  `omc_exchange.py` and `omc_canonical.py`.
- Core additions: `metadata`, `timeline.end`, `voices[].part`, key signatures for some
  voices only, more modes. A meter marker now always starts a new bar, so pickups can
  be written. Integers stop at 2^53 - 1 and `alter` at three semitones.
- Register extensions with schemas: analysis 0.2 (several named readings), grace,
  MIDI, notation and provenance.
- Add 39 conformance files with expected results and hashes, and `omc_migrate.py`.
- Interchange profile 0.4: compressed MusicXML, transposing parts, pickups, a key per
  part, titles, lyrics, slurs, articulation and dynamics; MIDI pedals are reported
  instead of rejected. 565 of 585 real scores import, up from 484.
- Record a second benchmark, writing and editing: OMC 12/12, MusicXML 12/12, ABC 11/12.
  The claim that OMC is easier for AI to understand is withdrawn.
- Published 0.2, 0.3 and 0.4 schemas and examples are unchanged, and now checked by a test.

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
