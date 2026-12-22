# Registered extensions

The core is complete without any of these. Each directory holds a JSON Schema.
References to events and voices are checked by `omc_validate.py`, which reports
extension errors apart from core errors.

| Name | Holds | Status |
| --- | --- | --- |
| [`omc.analysis/0.2`](omc.analysis/0.2/schema.json) | readings of harmony, phrase and emotion, each under its agent's name | current |
| [`omc.analysis/0.1`](omc.analysis/0.1/schema.json) | one anonymous reading | superseded by 0.2 |
| [`omc.instruments/0.1`](omc.instruments/0.1/schema.json) | the instrument of each voice, from a [fixed list](omc.instruments/0.1/instruments.json) | current |
| [`omc.tuning/0.2`](omc.tuning/0.2/schema.json) | reference pitch, size of the octave, tuning in cents, and the tuning of every scale | current |
| [`omc.tuning/0.1`](omc.tuning/0.1/schema.json) | reference pitch and tuning in cents, for letters only | superseded by 0.2 |
| [`omc.inflection/0.2`](omc.inflection/0.2/schema.json) | movement inside a note: curves of pitch in cents, vibrato, and curves of level | current |
| [`omc.inflection/0.1`](omc.inflection/0.1/schema.json) | curves of pitch and vibrato only | superseded by 0.2 |
| [`omc.feel/0.1`](omc.feel/0.1/schema.json) | swing: written time played long and short in turn | current |
| [`omc.form/0.1`](omc.form/0.1/schema.json) | sections and phrases as the maker states them, and which return | current |
| [`omc.open/0.1`](omc.open/0.1/schema.json) | passages the performer invents, with exact limits | current |
| [`omc.strokes/0.1`](omc.strokes/0.1/schema.json) | what each unpitched sound is: the instrument and how it is struck, beside a [shared list](omc.strokes/0.1/vocabulary.json) | current |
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
- **Expression:** in a glide, `from` is the note that glides and `to` the note whose
  pitch it reaches.
- **Tuning, expression:** their meaning in sound is defined in [PRODUCTION.md](../PRODUCTION.md).
  Spans end after they start and do not overlap within a voice. No tempo marker lies
  inside a tempo ramp. `riz` is the tremolo of Persian plucked instruments.
- **Tuning 0.2:** every tuned scale must be declared in the document, and give cents
  for exactly its degrees. Cents rise in the declared order, start at zero or above and
  stay below the period. A document should not carry both versions; if it does, 0.2 counts.
- **Inflection:** for curves of pitch and vibrato, events must be pitched; a curve of
  level may stand on any sounding event. Points move forward in time and end within the
  event. An event with a curve of pitch has no glide. Added levels lie between -127
  and 127. A document should not carry both versions; if it does, 0.2 counts.
- **Feel:** a swing ends after it starts, lasts a whole number of pairs of its unit,
  and does not overlap another for the same voice. Without `voices` it concerns all.
- **Form:** a statement by the maker of the piece, not a reading; readings belong in
  `omc.analysis`. Span ids are unique. Spans of one kind with the same voices do not
  overlap; a phrase may lie inside a section. `returns` names a span of the same kind
  that is listed earlier and starts earlier; `varied` needs `returns`. Form changes no sound.
- **Open:** passage ids are unique. Passages for one voice do not overlap, and no event
  of that voice is written inside its passage. A named scale is declared. A passage of
  `sounds` has no scale or range. The limits are defined in PRODUCTION.md, section 2.5.
- **Strokes:** a name already in the shared lists is not defined again. `of` names
  sounds that exist. The fields say how a sound is made, so that a system without that
  instrument can choose the nearest it has; they do not fix how it sounds.
- **Provenance:** steps run from oldest to newest. The last `result` must be the
  content hash of the document itself. `from` lists the hashes the step started from.
  The names are claims, not proof.

## Propose one

Use your own reversed domain and publish a schema. To register a name under `omc.`,
open an issue with the schema, an example, a reason it does not belong in the core,
and ideally two systems that would use it.
