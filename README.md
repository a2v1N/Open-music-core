# Open Music Core

## An open standard for music that AI agents can understand — without hearing it

**Current draft: 0.4 (conformance revision)** · Licences: [CC BY 4.0](LICENSE-SPEC) (specification), [Apache 2.0](LICENSE) (code) · [Open RFC](https://github.com/a2v1N/Open-music-core/issues/1)

Open Music Core represents the shared, explicit structure of music as data so agents can read, reason about and exchange musical ideas without needing audio input. Sound, performance and interpretation are related but distinct.

Founder: Arvin Nazari-moghaddam. Copyright (c) 2026 Arvin Nazari-moghaddam.

## Core principle

**The core keeps meaning fixed; creativity lives in interpretation, performance and extensions.**

- A small deterministic, platform-independent core.
- Exact rational time in quarter notes, independent of meter or tempo.
- A single source of truth for pitch; MIDI and frequency are derived.
- Interpretation and rendering are non-authoritative extensions.

## Three-layer architecture

### Layer 1 — Exact musical facts

Events, voices and a timeline. Example event in a 0.4 document:

```json
{
  "id": "e1",
  "voice": "v1",
  "at": [0, 1],
  "duration": [1, 1],
  "pitch": { "step": "E", "octave": 4 }
}
```

This is a quarter-note E4 starting at time zero, attached to declared voice v1. A complete document includes its spec, id and timeline. Rest and unpitched events are supported; rational pitch alterations can express microtones.

### Layer 2 — Meaning and relationships

Chord analysis, scale degree, phrasing, style and emotion live in versioned extensions, for example `omc.analysis/0.1`. Different agents may interpret the same core differently without modifying it.

### Layer 3 — Perceptual data

Audio-derived features, embeddings, timbre and performance characteristics can be exchanged using extensions. These are not authoritative core data.

## Try the current draft

- [0.4 schema](schema/0.4/schema.json) ([raw](https://raw.githubusercontent.com/a2v1N/Open-music-core/main/schema/0.4/schema.json))
- [0.4 example](examples/example-phrase-0.4.omc.json) ([raw](https://raw.githubusercontent.com/a2v1N/Open-music-core/main/examples/example-phrase-0.4.omc.json))
- [0.4 semantic conformance rules](schema/0.4/README.md)

Python 3.10+:

```sh
python -m pip install -r requirements.txt
python omc_validate.py examples/example-phrase-0.4.omc.json
python -m unittest discover -s tests -p 'test_*.py' -v
```

Full 0.4 producer conformance requires **both** JSON Schema validation and semantic validation. The reference validator implements both, reports document paths and exits nonzero on failure. Unknown namespaced extensions are accepted as opaque, non-authoritative data; core objects are strict. This validator checks the exact 0.4 draft, not arbitrary future versions.

## Reference MIDI and MusicXML interchange

The experimental [interchange profile 0.3](docs/interchange.md) converts
OMC 0.4 to and from Standard MIDI Files and uncompressed partwise MusicXML.
Every successful conversion creates a machine-readable compatibility report.
It preserves exact event timing within the supported grid and rejects
unrepresentable pitches rather than rounding them.

```sh
python omc_convert.py midi-export examples/example-phrase-0.4.omc.json phrase.mid
python omc_convert.py midi-import phrase.mid phrase-midi.omc.json
python omc_convert.py musicxml-export examples/example-phrase-0.4.omc.json phrase.musicxml
python omc_convert.py musicxml-import phrase.musicxml phrase-xml.omc.json
```

See the profile for supported features, limitations and the proposed optional
velocity extension. The core schema is unchanged.

An [independent MusicXML 4.0 XSD regression gate](docs/musicxml-xsd-validation.md)
runs in CI, including 100 reproducibly generated scores and negative controls.
The [independent reader gate](docs/independent-reader-validation.md) also checks
supported musical facts with Music21 and Mido, including actual Bach chorales.
Reader-specific limitations are reported separately from converter defects.

## Does it help agents?

Not shown yet. In a first small [benchmark](benchmark/README.md), three Claude
models read OMC and MusicXML equally well (120/120 each) and ABC slightly less well
(113/120, all errors from the smallest model). A harder test of writing and editing
is ready to run. Results from any model are welcome, including unfavourable ones.

## Earlier drafts

The original 0.2 [schema](schema/0.2/schema.json) and [example](examples/example-phrase.omc.json), and 0.3 [schema](schema/0.3/schema.json) and [example](examples/example-phrase-0.3.omc.json), remain available unchanged. See the [migration rules](schema/0.4/README.md#migrating-from-03) and [changelog](CHANGELOG.md). Drafts are not interchangeable: use the schema matching the document's `spec`. Compatibility and migration are goals for the path to 1.0, not guarantees across experimental 0.x versions.

## Path to a global standard

1. Gather feedback from composers, musicians, researchers and agent builders.
2. Define conformance fixtures, a canonical serialization and migration rules.
3. Build interoperable MIDI and MusicXML converters and document unavoidable loss; explore audio tooling.
4. With adoption, approach relevant standards communities such as the MIDI Association, W3C or IETF.

The repository contains scoped reference converters and reviewer experiments, not yet full production MIDI/MusicXML interoperability or an audio SDK.

Feedback: [RFC issue #1](https://github.com/a2v1N/Open-music-core/issues/1) · [Contributing](CONTRIBUTING.md)

## Licensing

Open Music Core is free to use, including commercially.

- **Specification, schemas, examples and documentation** (`schema/`, `examples/`, `docs/`, Markdown files and `llms.txt`): [CC BY 4.0](LICENSE-SPEC). Credit Arvin Nazari-moghaddam and Open Music Core.
- **Software** (Python code, tests, configuration and everything else): [Apache License 2.0](LICENSE).
- **Name**: see the [name policy](TRADEMARK.md). You may always say truthfully that your product supports Open Music Core.

Your own music and OMC documents belong to you; using the format places no licence on them. Copies received earlier under the MIT License keep those rights. Third-party material keeps its own licence.
