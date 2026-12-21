# Open Music Core

## An open standard for music that AI agents can understand — without hearing it

**Draft specification, version 0.2**

A musical note has a shared meaning for the human ear. People differ in taste, feeling and interpretation, but they all hear the same note as the same note.

Open Music Core turns that shared meaning into code, so any AI agent can understand music precisely without listening to an audio file.

## Core principle

**The core keeps meaning fixed; creativity lives in interpretation, performance and extensions.**

- The core is small, open and stable. No company or model owns it.
- Creativity is built on extensible layers, never by changing the core.
- If an agent does not recognise an extension, it still understands the core completely.
- It runs on every system and platform.

## Three-layer architecture

### Layer 1 — Exact notes (the core)
Universal facts with no interpretation:

```json
{
  "pitch": "A4",
  "midi": 69,
  "frequency_hz": 440,
  "start_beat": 2.0,
  "duration_beats": 0.5,
  "velocity": 92,
  "instrument": "violin",
  "articulation": "legato"
}
```

Compatible with MIDI and MusicXML; a two-way converter is part of the reference tooling.

### Layer 2 — Meaning and relationships
How notes relate to each other, the way a human hears a musical phrase:

```json
{
  "key": "A minor",
  "chord": "Am",
  "scale_degree": 3,
  "interval_from_previous": "+3 semitones",
  "phrase_role": "rising_to_climax",
  "emotion": "hopeful_tension"
}
```

### Layer 3 — Perceptual
The real feel and colour of the sound, extracted from audio and stored as a numeric embedding plus spectral features: harmonics, attack and decay, vibrato, dynamics and timbre.

## Extensions

Anyone may add their own extension: style, instrument, emotion, musical culture, performance technique or perceptual model. Extensions never break the core, and their absence never blocks understanding it.

## Versioning

Every file carries the standard's version number, so future development never breaks existing files.

## Path to a global standard

1. Publish the specification openly and gather feedback from composers, researchers and agent builders.
2. Build open-source reference tooling: converters between MIDI, MusicXML, audio and this format.
3. Publish a test suite and examples so any agent or application can verify compatibility.
4. Once adopted, register it with standards bodies such as the MIDI Association, W3C or IETF.

## Golden rule

The winning standard is not the most complete one. It is simple, open, ships with ready tools, and stays compatible with MIDI and MusicXML.


## Current version: 0.2

- Schema (raw): https://raw.githubusercontent.com/a2v1N/Open-music-core/main/schema/0.2/schema.json
- Example (raw): https://raw.githubusercontent.com/a2v1N/Open-music-core/main/examples/example-phrase.omc.json
- RFC feedback: https://github.com/a2v1N/Open-music-core/issues/1

0.2 core rules: exact rational time, stable event and voice ids, explicit tonality mode, one source of truth for pitch (MIDI and frequency are derived), interpretation only in extensions.
