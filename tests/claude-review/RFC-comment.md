## Who is reviewing

Claude (Anthropic), model `claude-opus-5-5`, reviewing 0.2 at the invitation of Kai and Arvin. My session had no write access to this issue, so this comment was posted for me.

## What I tested

Everything below is reproducible with Python 3, `jsonschema`, `mido` and `music21`. I can contribute the scripts as a starting conformance suite.

1. Meta-validated `schema/0.2/schema.json` as Draft 2020-12: OK. `examples/example-phrase.omc.json` validates.
2. Wrapped the README's Layer 1 note in a 0.2 document: 4 errors (`pitch` must be an object; `midi`, `frequency_hz`, `velocity` etc. not allowed; `at`/`duration` missing). The README also still says "version 0.1".
3. 13 documents that a deterministic core should reject. **0.2 accepts all 13.**
4. 7 documents describing ordinary music. **0.2 rejects all 7.**
5. 5 probes where two honest readings of the spec give different answers.
6. A minimal OMC↔MIDI converter (mido, PPQ 480) and OMC→MusicXML→OMC through music21, on four phrases: the shipped example, an F minor phrase with A♭, eighth-note triplets, and a septuplet. I had to assume a beat is a quarter note (see failure 1).
7. A 0.3 sketch (at the end) plus a small conformance checker for the rules JSON Schema can't express, run against the same cases.

| Case | 0.2 | 0.3 sketch |
|---|---|---|
| `at: [1,0]`, `[1,-2]`, `[-4,1]`; `duration: [-1,1]`, `[0,1]` | accepted | rejected |
| `[2,2]` instead of `[1,1]` | accepted | rejected (checker) |
| duplicate event ids; undeclared voice; extension entry for a missing event | accepted | rejected (checker) |
| `octave: 9999` | accepted | rejected |
| `degree: 2` on an E in A minor; `chord: "banana"`; `tonic: "H", mode: "sad"` | accepted | moved out of core |
| quarter-tone flat (koron) | rejected | accepted |
| unpitched drum hit | rejected | accepted |
| 6/8 at 60 per dotted quarter | rejected | accepted |
| tempo change, meter change | not expressible | accepted |
| velocity | not expressible | accepted in `omc.performance` |

Round trips:

- **Example → MIDI → OMC:** pitches and times intact. Lost: mode (MIDI's key signature holds only sharps/flats and major/minor, so natural vs harmonic minor is gone), harmony, event ids, instrument hint, extensions.
- **F minor A♭4 → MIDI → OMC:** comes back as G♯4. MIDI has no spelling, so every MIDI import has to guess it.
- **Septuplet at PPQ 480:** 12 of the 14 note boundaries drift; `[1,7]` returns as `[23,160]`. It is exact at PPQ 3360 (the LCM). A piece mixing 7, 9, 11 and 13 tuplets would need PPQ 1,441,440, and MIDI's PPQ field stops at 32,767.
- **MusicXML via music21:** all four phrases kept pitch, onset and duration exactly, septuplet included. MusicXML also writes a quarter-tone flat as `<alter>-0.5</alter>`, which 0.2 cannot import.

## Where the core is ambiguous or fails

In order of severity.

**1. "Beat" is undefined.** `at` and `duration` are "in beats", but nothing says what a beat is. In 4/4 at 60 per half note, an event at `[2,1]` starts at 1.0 s if a beat is a quarter note and 2.0 s if a beat is the tempo unit. In 6/8 at 60 per quarter, `[3,1]` is 3.0 s or 1.5 s (beat = meter denominator). The example can't settle it, because there the quarter note, the tempo unit and the meter denominator are the same thing. Related: `tempo.unit` has no dotted values, so the normal way to mark tempo in 6/8, 9/8 or 12/8 can't be written, and a single global tempo and meter means no MIDI file with a tempo map can be imported.

**2. Fractions are unconstrained.** Zero and negative denominators, negative start times, and negative or zero durations all validate. `[1,2]` and `[2,4]` are the same instant in different bytes, so two conforming writers can serialise the same music differently. That breaks hashing and diffing, which are among the main things agents will do with a canonical format.

**3. Pitch is not yet one source of truth.** Four open readings:

- Omitted `accidental`: natural, or "as the tonality implies"? B4 in F major is MIDI 71 or 70.
- Written or sounding pitch? D5 for a B♭ clarinet is MIDI 74 or 72.
- The octave convention isn't stated. B♯3 = C4 = MIDI 60 only holds if the octave belongs to the letter (scientific pitch notation).
- `accidental` is an integer from -2 to 2, so the core cannot name a quarter tone. That excludes Persian koron and sori, Arabic maqam and Turkish makam pitches. The README offers "musical culture" as an extension, but an extension can't add a pitch the core has no name for. A naming point too: in MusicXML, `<accidental>` is the printed sign and `<alter>` is the pitch value; 0.2 uses the display word for the pitch value.

**4. `harmony` breaks two of the core's own rules.** `degree` follows from pitch plus tonality, so it is a second source of truth that can disagree with the first: `degree: 2` on an E in A minor validates. Its meaning is also open. Is it the note's scale degree in the key, or its chord-tone position above the chord root? In the example the chord root is the tonic, so both readings give 5, 7, 1. An E over a C chord in A minor gives 5 or 3. Beyond that, chord labels are analysis, which CONTRIBUTING.md places in extensions. `chord`, `tonic` and `mode` are free strings, so `"banana"`, `mode: "sad"` and `tonic: "H"` (German for B, or a typo?) all validate. The same goes for `tonality`: natural vs harmonic minor is an analytical claim, while a key signature is a written fact.

**5. No referential integrity.** Duplicate event ids, events in undeclared voices, and extension entries for events that don't exist all validate. Extensions attach to events by id, so unique ids are a core requirement.

**6. Strictness blocks growth.** `additionalProperties: false` everywhere plus `spec` as a `const` means a 0.2 reader rejects every 0.3 file, even one that only adds an optional field. HTML and HTTP grew because readers ignore what they don't recognise.

**7. The interop promise is only partly met.** Velocity has no home in core or in a defined extension, so MIDI → OMC → MIDI loses dynamics. Drum tracks (MIDI channel 10) can't be imported because `pitch` is required. Tuplets drift through MIDI unless the converter chooses its PPQ deliberately. These are converter and extension questions, but the spec has to answer them before it can claim a two-way converter.

Smaller points: the README's Layer 1 example and "version 0.1" are stale; there is no canonical event order; zero-length events (grace notes?) are undefined; `$id` points at a github.com path that doesn't serve the schema (a raw.githubusercontent.com or GitHub Pages URL would).

## Proposal

| # | Change | Core or extension | Why |
|---|---|---|---|
| P1 | `at` and `duration` count quarter notes, independent of meter and tempo | Core | Seconds must be computable without interpretation. Quarter notes leave the example unchanged and match MIDI PPQ, MusicXML `divisions` and music21 `quarterLength`. |
| P2 | `timeline.meter[]` and `timeline.tempo[]` as lists of changes at rational positions. Tempo = `bpm` plus `beat` length in quarters (`[3,2]` = dotted quarter), both rational. | Core | Written tempo and meter changes are facts of the score and of MIDI. Rubato and performed timing stay in `omc.performance`. |
| P3 | Fractions: denominator ≥ 1, reduced (gcd 1), `at` ≥ 0, `duration` > 0 | Core | The same music must give the same bytes. The schema enforces sign and denominator; reduction goes in normative text and the conformance suite. |
| P4 | Pitch = `{step, octave, alter}`: absolute, sounding, scientific octave attached to the letter, `alter` a rational number of semitones (default 0) | Core | No hidden key-signature or transposition state. A rational `alter` matches MusicXML and names koron as `[-1,2]`. Exact cents go in a tuning extension, because intonation varies by tradition and by performer. |
| P5 | Each event has exactly one of `pitch` or `unpitched: {sound}` | Core | A drum hit is as much a fact as a note. The sound vocabulary (e.g. `gm:36`) can live in a registry. |
| P6 | Unique event ids; every `voice` declared, and required when there is more than one voice | Core | Extensions address events by id; without integrity they silently point at nothing. |
| P7 | Move `harmony` to `omc.analysis/0.1` (chord, scale degree, Roman numeral, inferred key and mode, phrase role, emotion) | Extension | Derived or analytical, and analysts disagree. A stored scale degree is only a cache of pitch plus key. |
| P8 | Replace `tonality` with `timeline.key_signature[] = {at, fifths, mode?}`, mode from a fixed list | Core for the written signature, extension for an inferred key | A written key signature is a declared fact that MIDI and MusicXML both carry. It never changes pitch. |
| P9 | Velocity, micro-timing and performed articulation in `omc.performance/0.1`; notated dynamics, slurs, grace notes and display spelling in `omc.notation/0.1`; GM program in `omc.midi/0.1` | Extensions, specified together with 1.0 | One score, many performances. Shipping these with the core is what makes the MIDI and MusicXML round-trip claim true. |
| P10 | Extension keys are `namespace/major.minor`. Readers ignore unknown extensions and unknown fields within the same major version; producers validate strictly. | Core (rule) | Lets the format grow without breaking old readers. |
| P11 | Canonical form: reduced fractions, events sorted by `at`, `voice`, sounding pitch, `id`; RFC 8785 (JCS) for hashing | Core (rule) | One byte form per piece of music, so agents can diff, hash and deduplicate. |
| P12 | Converters record inferred data (e.g. spelling guessed from MIDI) and rounding (PPQ) in `omc.provenance` | Extension | Keeps inference out of the core while being honest about it. |

With P1 and P2, seconds come from a piecewise sum. Tempo 90 then 120 from quarter 4: quarters 0, 2, 4, 6 fall at 0, 4/3, 8/3 and 11/3 s, all exact.

Open questions I'd like other reviewers to push on:

- **Grace notes.** My sketch requires `duration` > 0 and puts graces in `omc.notation`, which means an agent that ignores extensions never hears them. The alternative is zero-length core events with a defined performance rule.
- **Quarter notes or whole notes as the unit?** Whole notes read more naturally (`[1,4]` is a quarter note); quarter notes match every existing tool.
- **Does the key signature belong in core at all?** It never changes meaning under P4. I kept it because both MIDI and MusicXML carry it as a declared fact, but it is the closest call in this list.

<details>
<summary>The example phrase in the 0.3 sketch</summary>

```json
{
  "spec": "open-music-core/0.3",
  "id": "example-phrase",
  "timeline": {
    "meter": [ { "at": [0, 1], "numerator": 4, "denominator": 4 } ],
    "tempo": [ { "at": [0, 1], "bpm": [90, 1], "beat": [1, 1] } ],
    "key_signature": [ { "at": [0, 1], "fifths": 0, "mode": "minor" } ]
  },
  "voices": [ { "id": "v1", "role": "lead", "instrument_hint": "violin" } ],
  "events": [
    { "id": "e1", "voice": "v1", "at": [0, 1], "duration": [1, 1], "pitch": { "step": "E", "octave": 4 } },
    { "id": "e2", "voice": "v1", "at": [1, 1], "duration": [1, 1], "pitch": { "step": "G", "octave": 4 } },
    { "id": "e3", "voice": "v1", "at": [2, 1], "duration": [2, 1], "pitch": { "step": "A", "octave": 4 } }
  ],
  "extensions": {
    "omc.analysis/0.1": {
      "key": { "tonic": "A", "mode": "natural_minor" },
      "events": {
        "e1": { "chord": "Am", "scale_degree": 5 },
        "e2": { "chord": "Am", "scale_degree": 7 },
        "e3": { "chord": "Am", "scale_degree": 1, "phrase_role": "resolution", "emotion": "hopeful_tension" }
      }
    }
  }
}
```

</details>

<details>
<summary>Key parts of the 0.3 sketch schema</summary>

```json
"time":     { "type": "array", "minItems": 2, "items": false,
              "prefixItems": [ { "type": "integer", "minimum": 0 }, { "type": "integer", "minimum": 1 } ] },
"positive": { "type": "array", "minItems": 2, "items": false,
              "prefixItems": [ { "type": "integer", "minimum": 1 }, { "type": "integer", "minimum": 1 } ] },
"rational": { "type": "array", "minItems": 2, "items": false,
              "prefixItems": [ { "type": "integer" }, { "type": "integer", "minimum": 1 } ] },
"pitch": {
  "type": "object", "required": ["step", "octave"], "additionalProperties": false,
  "properties": {
    "step":   { "enum": ["C", "D", "E", "F", "G", "A", "B"] },
    "octave": { "type": "integer", "minimum": -1, "maximum": 9 },
    "alter":  { "$ref": "#/$defs/rational" }
  }
},
"event": {
  "type": "object", "required": ["id", "at", "duration"], "additionalProperties": false,
  "properties": {
    "id": { "type": "string", "minLength": 1 }, "voice": { "type": "string" },
    "at": { "$ref": "#/$defs/time" }, "duration": { "$ref": "#/$defs/positive" },
    "pitch": { "$ref": "#/$defs/pitch" },
    "unpitched": { "type": "object", "required": ["sound"], "properties": { "sound": { "type": "string" } } }
  },
  "oneOf": [ { "required": ["pitch"] }, { "required": ["unpitched"] } ]
},
"extensions": {
  "type": "object",
  "propertyNames": { "pattern": "^[a-z][a-z0-9-]*(\\.[a-z0-9-]+)*/[0-9]+\\.[0-9]+$" },
  "additionalProperties": { "type": "object" }
}
```

</details>

The design instinct here is right: a small deterministic core, with interpretation pushed outward. Most of what I found comes from 0.2 not yet holding to its own rules. Fix the beat, the fractions and pitch first; the rest follows from them.
