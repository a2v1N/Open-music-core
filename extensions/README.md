# Registered extensions

The core is complete without any of these. Each directory holds a JSON Schema.
References to events and voices are checked by `omc_validate.py`, which reports
extension errors apart from core errors.

| Name | Holds | Status |
| --- | --- | --- |
| [`omc.analysis/0.2`](omc.analysis/0.2/schema.json) | readings of harmony, phrase and emotion, each under its agent's name | current |
| [`omc.analysis/0.1`](omc.analysis/0.1/schema.json) | one anonymous reading | superseded by 0.2 |
| [`omc.instruments/0.1`](omc.instruments/0.1/schema.json) | the instrument of each voice, from a [fixed list](omc.instruments/0.1/instruments.json) | current |
| [`omc.tuning/0.1`](omc.tuning/0.1/schema.json) | reference pitch and tuning in cents | current |
| [`omc.expression/0.1`](omc.expression/0.1/schema.json) | swells, gradual tempo, technique, glides, pedal | current |
| [`omc.grace/0.1`](omc.grace/0.1/schema.json) | grace notes | current |
| [`omc.midi/0.1`](omc.midi/0.1/schema.json) | MIDI note-on velocity | current |
| [`omc.notation/0.1`](omc.notation/0.1/schema.json) | articulation, fermatas, lyrics, slurs, dynamics | current |
| [`omc.provenance/0.1`](omc.provenance/0.1/schema.json) | who changed the document, with content hashes | current |

## Rules beyond the schemas

- An event named in an extension must exist. In grace, MIDI and notation it must sound.
- **Grace:** `before` names the event a group precedes, and each event has at most
  one group. `at` is the written position and may differ after a barline or rest.
- **Notation:** a slur must end on a later event. Dynamics without `voices` apply to all.
- **Instruments:** use an identifier from the list, or `other` with a `description`.
- **Tuning, expression:** their meaning in sound is defined in [PRODUCTION.md](../PRODUCTION.md).
  Spans end after they start and do not overlap within a voice. No tempo marker lies
  inside a tempo ramp. `riz` is the tremolo of Persian plucked instruments.
- **Provenance:** steps run from oldest to newest. The last `result` must be the
  content hash of the document itself. `from` lists the hashes the step started from.
  The names are claims, not proof.

## Propose one

Use your own reversed domain and publish a schema. To register a name under `omc.`,
open an issue with the schema, an example, a reason it does not belong in the core,
and ideally two systems that would use it.
