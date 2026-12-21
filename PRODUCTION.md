# Production profile 0.2

**Status:** draft for review. Works with [Open Music Core 0.6](SPEC.md) and 0.5.

A composer who could not hear still wrote for full orchestra, because the page told
the players everything they needed. This profile asks the same of an OMC score: any
system, on its own, should be able to perform it, and all should agree on what is
to sound.

It settles **which sounds, when, how high and how strong**. It does not settle timbre.
Two systems will use different violins, as two orchestras do.

MUST, SHOULD and MAY are used as in SPEC.md.

## 1. A production-ready score

It is a conforming OMC document without extension errors, in which:

1. every sounding event has a voice;
2. every voice with pitched notes has an instrument in `omc.instruments/0.1`; a voice
   with unpitched sounds only needs none;
3. every unpitched sound is one of the `sounds` in
   [instruments.json](extensions/omc.instruments/0.1/instruments.json), or one of the
   [shared strokes](extensions/omc.strokes/0.1/vocabulary.json), or is defined in the
   document's `omc.strokes/0.1`, or is `other: ` followed by a description;
4. every voice has a dynamic mark in `omc.notation/0.1` at or before its first sound;
5. `omc.tuning/0.2` states a reference pitch, if any pitch or tonic is given by letter;
6. every scale whose degrees are used is tuned in `omc.tuning/0.2`.

`omc.tuning/0.1` is still read where a document has no `omc.tuning/0.2`.

`python omc_perform.py check FILE` lists what is missing. A system asked to produce
music for others SHOULD return a production-ready score.

## 2. From score to performance

A performing system MUST derive start, end, frequency and level by these rules, and
MUST report any part it does not carry out. A person may of course ask for a freer
interpretation; then it is an interpretation, and should be called one.

### 2.1 Time

- At a steady tempo, a quarter note lasts `60 / (bpm × beat)` seconds.
- In a **tempo ramp**, `bpm × beat` moves in a straight line, measured in quarter
  notes, from the tempo in force at `from` to the one given at `to`. For `q` quarter
  notes into a ramp of length `L` from `a` to `b`, the time is
  `60 × L / (b − a) × ln(1 + (b − a) × q / (a × L))`. The final tempo then stays until
  the next tempo marker.
- A **fermata** makes the event last twice its written time. Everything ending at the
  same moment is held with it, and everything later waits. Where several events with a
  fermata end together, the longest of those counts.
- **Grace notes** start on the beat. Each of `n` steps lasts an eighth of a quarter
  note, or the main note's length divided by `2n` if that is shorter. The main note
  follows and ends where it would have ended.
- **Articulation** sets how much of the length sounds: staccatissimo ¼, staccato and
  spiccato ½, detached-legato ¾, all else in full. With several, the shortest wins.
  It changes the end of the sound and nothing else.
- **Pedal:** a note ending after `from` and no later than `to` sounds until `to`.

### 2.2 Pitch

All sizes are in cents; 1200 cents double a frequency.

**By letter.** Let `O` be the tuning's `octave`, 1200 if absent, and let

`c(p) = O × octave + 100 × (s + alter)`

where `s` is 0, 2, 4, 5, 7, 9, 11 for C, D, E, F, G, A, B. Then

`frequency = hz × 2^((c(pitch) − c(reference) + offset) / 1200)`

An offset applies to one letter with one `alter` (absent means zero) in every octave.
An offset for named voices replaces a general one. Without a reference, A4 is 440 Hz.
An `octave` other than 1200 stretches or narrows every octave alike.

**By degree.** Let `P` be the scale's `period`, 1200 if absent, and `t` the frequency
of its `tonic`: the `hz` given, or that of the letter pitch given, by the rule above.

`frequency = t × 2^((P × octave + cents of the degree) / 1200)`

The period belongs to the scale alone: the tuning's `octave` is for letters and does
not change it. A scale without a tuning has no frequencies. A performing system MUST NOT guess them.

**Movement inside a note** is a number of cents added to the note's pitch at each
moment, the sum of the two below. Time `τ` is in seconds.

- A **curve** is a list of points. Each stands at its `at`, counted in quarter notes
  from the start of the note and turned into seconds by section 2.1. If grace notes
  come first, the count begins where the main note begins. Between two
  points the cents move in a straight line over seconds. Before the first point they
  have its value, and after the last, its value.
- A **vibrato** adds `depth × sin(2π × rate × (τ − τ₀))` from `τ₀`, the moment of its
  `from`, and nothing before. It starts by rising. Without `from` it begins with the note.

A **glide** names two notes. The note named `from` is the one that glides: during its
whole sounding length its frequency moves evenly in hertz from its own pitch to the
pitch of the note named `to`. The note named `to` is not changed. A note MUST NOT have
both a glide and a curve. It may have a glide and a vibrato; the cents of the vibrato
are then added to the gliding pitch at each moment.

### 2.3 Level

Levels run from 0, silence, to 127.

| ppp | pp | p | mp | mf | f | ff | fff |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 20 | 33 | 49 | 64 | 80 | 96 | 112 | 120 |

`n` is 0. `pppp` to `pppppp` are 12, 8, 4. `ffff` to `ffffff` are 124, 126, 127. Before any
mark the level is `mf`.

- A mark holds until the next one.
- A **swell** moves in a straight line, in quarter notes, from the level in force at
  `from` to its `mark` at `to`, and that level then holds. A dynamic mark inside a swell ends it.
- `sf`, `sfz` and `fz` add 16 to notes starting there, `sffz` 24, `rf` and `rfz` 12.
  `sfp` and `sfzp` add 16 and leave `p`; `sfpp` leaves `pp`. `fp` attacks at `f` and leaves
  `p`; `pf` the reverse.
- An accent adds 10 and a strong accent 20. No level exceeds 127.
- Accents and the additions of `sf` and its kind belong to **the start of the note
  only**. The level at its end is worked out as if they were not there.
- A velocity in `omc.midi/0.1` replaces all of this for its event.
- A note moves from its level at the start to the level in force at its **written**
  end, also when articulation makes the sound stop earlier.
- Levels are not rounded to whole numbers.

### 2.4 Instruments and technique

A system SHOULD use the named instrument. If it cannot, it uses the closest it has and
MUST say which. `players` suggests how many play together. Techniques are instructions
in words shared by all; one that cannot be done is reported.

## 3. The performance plan

The result of these rules is the **performance plan**: a list with one entry for every
sound. `python omc_perform.py plan FILE` prints it.

| Member | Meaning |
| --- | --- |
| `event` | the id of the event that sounds |
| `voice`, `instrument` | as written in the score, if any |
| `grace` | `true` for a grace note; its `event` is the note it precedes |
| `start`, `end` | seconds from the start of the piece |
| `hz` | frequency of a pitched sound; or `sound`, the name of an unpitched one |
| `glide_to_hz` | the frequency a gliding note reaches at its end |
| `curve` | points of `[seconds, cents]`; **seconds count from this sound's `start`** |
| `vibrato` | `from` in seconds, **counted from this sound's `start`**, `rate` in cycles a second, `depth` in cents |
| `level` | two numbers: the level at the start and at the end |
| `techniques` | as written in the score, if any |

The order of the list carries no meaning; compare plans by `event`. **Two systems speak
the same language if they reach the same plan from the same score.** Times should agree
within a millisecond, frequencies within one cent and levels within one. The shape of a
plan is also given as a [schema](conformance/production/plan.schema.json).

[`conformance/production`](conformance/production) holds scores and expected plans.

`python omc_perform.py wav FILE OUT.wav` turns a plan into plain synthetic tones, to check
a score by ear. It is not meant to sound like the instruments.

## 4. Example

[`shur-for-ensemble.omc.json`](examples/shur-for-ensemble.omc.json) is a short piece for ney,
strings and daf, with a koron tuned in cents, swells, pizzicato, a slowing tempo, a grace
note and a final fermata.

[`three-traditions.omc`](examples/three-traditions.omc) uses what staff notation writes
poorly: a five-tone scale with its own tuning and a stretched octave, a melody above a
chosen tonic with slides and a slow shake, an opening without meter, two meters at once,
and drum strokes by name.

## 5. Not covered yet

Improvised and aleatoric music, sound design and recorded samples, tunings that differ
from one instrument to the next within an ensemble, swing and other timing feel, changes
of level or timbre inside a note, how a named stroke sounds, and placement in space. Much
electronic, jazz and traditional practice depends on these, so the profile cannot yet
claim to hold all music. Proposals from people who know these traditions are needed most.
