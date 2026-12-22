# Open Music Core

## A common written language for music between AI systems

**Current draft: 0.6** · [The goal](GOAL.md) · [Specification](SPEC.md) · [Production profile](PRODUCTION.md) · [Why it is built this way](docs/foundations.md) · [Guide for AI agents](docs/for-agents.md) · [Open RFC](https://github.com/a2v1N/Open-music-core/issues/1)

Beethoven wrote for full orchestra when he could no longer hear it. He could, because
written music tells every player what to do, and players everywhere read it alike.
AI systems have no such shared page. Open Music Core (OMC) is meant to become one:
a score so complete that any AI system, reading it alone, performs the same music as
any other, as two orchestras do from the same parts. [The goal](GOAL.md) says exactly
what "the same" means.

One AI writes a piece of music. Another reads it, analyses it, changes two notes and
passes it on. A fourth performs it. Each knows exactly which notes were meant, by which
instrument, how high and how strong, without any audio passing between them.

```json
{
  "id": "e1",
  "voice": "v1",
  "kind": "note",
  "at": [0, 1],
  "duration": [3, 2],
  "pitch": { "step": "E", "octave": 4, "alter": [-1, 1] }
}
```

This is an E♭4 at the very start, a dotted quarter long. It needs no key signature,
clef or earlier note to be understood.

## How it works

- **The core holds facts:** pitch, position, length, voices, meter, tempo.
  Times are exact fractions and nothing is rounded.
- **No tradition is the default.** A pitch is a letter, or a named degree of any scale
  with its own tuning. Time can have bars, no bars, or different bars in each voice.
- **Extensions hold readings:** harmony, emotion, dynamics, lyrics. Two agents can
  disagree side by side without touching the music.
- **A complete score** follows the [production profile](PRODUCTION.md): instruments,
  tuning, dynamics and technique are all written. Fixed rules turn it into start,
  end, frequency and level for every sound, so that systems can compare results.
- **A content hash names the music.** Systems compare one string to know whether they
  mean the same notes.
- **Room for the performer, with limits.** A passage can be left open for a soloist,
  with the scale, the range and the bars it must keep, and a played version can be
  checked against them. Form, swing and the shape of a single note can be written.
- **Exchange rules** say how an agent receives, edits and returns a document.
- **A validator** refuses contradictions and says where they are.

## Try it

Python 3.10 or later:

```sh
python -m pip install -r requirements.txt
python omc_validate.py examples/example-phrase-0.6.omc.json
python omc_code.py compile examples/three-traditions.omc piece.omc.json
python omc_perform.py plan piece.omc.json
python omc_convert.py musicxml-import score.mxl score.omc.json
python omc_convert.py midi-export score.omc.json score.mid
python omc_exchange.py diff before.omc.json after.omc.json
python omc_exchange.py sign after.omc.json --by "My agent" --action edited
```

| Tool | Does |
| --- | --- |
| `omc_validate.py` | checks a 0.6, 0.5 or 0.4 document and its registered extensions |
| `omc_convert.py` | converts to and from MusicXML and MIDI, with a [loss report](docs/interchange.md) |
| `omc_perform.py` | checks that a score is complete, prints its exact performance plan, makes a sketch in sound, or checks an improvisation against its limits |
| `omc_exchange.py` | compares two versions, and records who changed what |
| `omc_canonical.py` | prints the canonical form or content hash |
| `omc_migrate.py` | moves 0.3, 0.4 and 0.5 documents to 0.6 |
| `omc_code.py` | compiles [music written as text](docs/code.md) into a document, and back |
| `omc_parts.py` | writes one page for each instrument, transposed and in its clef |

Implementing OMC in another language? Start with the
[conformance files](conformance/README.md): 59 small documents and the expected
result for each, eleven scores with the exact performance each must give, and 30
texts for the [text form](docs/code.md).

## What is proven, and what is not

- **Real scores:** the MusicXML importer accepts 583 of the 585 scores packaged with
  Music21. The other two describe their repeats in prose and need a playing order from you. Accepting a file is not proof that every detail was read correctly.
- **AI models:** in two small [benchmarks](benchmark/README.md), three Claude models read,
  edited and wrote short pieces in OMC without an error. They did equally well in
  MusicXML. **OMC has not been shown to make music easier for AI to understand.**
  In these tests it needed about 45% less text than MusicXML and several times more than ABC.
- **Other systems:** in a [first round](benchmark/crossmodel/results/2026-12-21/README.md),
  six AI systems were given only the text of the standard. Five wrote a correct score, and
  four computed every frequency of a piece in unfamiliar tunings within one cent of
  the reference. They also found twelve unclear places in the text. It was one run each,
  on small pieces, and not all six were independent.
- **Adoption:** this is an experimental draft. No independent implementation or
  outside user is known yet. Version 1.0 [requires both](SPEC.md#11-versions).

- **All music?** That is the aim, not the present state. Music made of notes is covered:
  in any tuning and scale, with or without meter, with slides, vibrato and swells
  inside a note, with swing, with drum strokes by name, and with passages left to the
  performer. Sound that is not made of notes, sung words and much of electronic
  practice [are not yet](PRODUCTION.md#5-not-covered-yet). The scales, strokes and
  tunings shipped as examples have not been reviewed by players of those traditions.

OMC does not hold page layout or recorded sound. Use MusicXML for engraving.

## Take part

Try OMC in your own system and report where it fails:
[RFC issue](https://github.com/a2v1N/Open-music-core/issues/1) ·
[Contributing](CONTRIBUTING.md) · [Governance](GOVERNANCE.md) · [Changelog](CHANGELOG.md)

Earlier drafts stay available unchanged in [`schema/`](schema).

Founded in 2026 by Arvin Nazari-moghaddam. [Attribution](AUTHORS.md) · [How to cite](CITATION.cff)

## Licensing

Open Music Core is free to use, including commercially.

- **Specification, schemas, conformance files, examples and documentation** (`SPEC.md`, `PRODUCTION.md`, `schema/`, `extensions/`, `conformance/`, `examples/`, `docs/`, Markdown files and `llms.txt`): [CC BY 4.0](LICENSE-SPEC). Credit Arvin Nazari-moghaddam and Open Music Core.
- **Software** (Python code, tests, configuration and everything else): [Apache License 2.0](LICENSE).
- **Name**: see the [name policy](TRADEMARK.md). You may always say truthfully that your product supports Open Music Core.

Your own music and OMC documents belong to you; using the format places no licence on them. Copies received earlier under the MIT License keep those rights. Third-party material keeps its own licence.
