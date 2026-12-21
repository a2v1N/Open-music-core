# Production profile 0.1

**Status:** draft for review. Works with [Open Music Core 0.5](SPEC.md).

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
2. every voice with pitched notes has an instrument in `omc.instruments/0.1`;
3. every unpitched sound is one of the `sounds` in
   [instruments.json](extensions/omc.instruments/0.1/instruments.json), or
   `other: ` followed by a description;
4. every voice has a dynamic mark in `omc.notation/0.1` at or before its first sound;
5. `omc.tuning/0.1` states a reference pitch, if there are pitched notes.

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
  same moment is held with it, and everything later waits. Where several end together,
  the longest counts.
- **Grace notes** start on the beat. Each of `n` steps lasts an eighth of a quarter
  note, or the main note's length divided by `2n` if that is shorter. The main note
  follows and ends where it would have ended.
- **Articulation** sets how much of the length sounds: staccatissimo ¼, staccato and
  spiccato ½, detached-legato ¾, all else in full. With several, the shortest wins.
- **Pedal:** a note ending after `from` and no later than `to` sounds until `to`.

### 2.2 Pitch

`frequency = hz × 2^(d / 12)`, where `d` is the distance in semitones from the reference
pitch to the event's pitch, including `alter`, plus any offset in cents divided by 100.

An offset applies to one letter with one `alter` (absent means zero) in every octave.
An offset for named voices replaces a general one. Without a reference, A4 is 440 Hz.
The octave is always 2:1 in this version.

A **glide** moves evenly in hertz from its note's pitch to the target's during the note.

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
- A velocity in `omc.midi/0.1` replaces all of this for its event.
- A sustained note moves from its level at the start to the level at its written end.

### 2.4 Instruments and technique

A system SHOULD use the named instrument. If it cannot, it uses the closest it has and
MUST say which. `players` suggests how many play together. Techniques are instructions
in words shared by all; one that cannot be done is reported.

## 3. The performance plan

`python omc_perform.py plan FILE` prints the result of these rules: for every sound its
start and end in seconds, its frequency in hertz and its level. **Two systems speak the same
language if they reach the same plan from the same score.** Times should agree within a
millisecond, frequencies within one cent and levels within one.

[`conformance/production`](conformance/production) holds scores and expected plans.

`python omc_perform.py wav FILE OUT.wav` turns a plan into plain synthetic tones, to check
a score by ear. It is not meant to sound like the instruments.

## 4. Example

[`shur-for-ensemble.omc.json`](examples/shur-for-ensemble.omc.json) is a short piece for ney,
strings and daf, with a koron tuned in cents, swells, pizzicato, a slowing tempo, a grace
note and a final fermata.

## 5. Not covered yet

Improvised and aleatoric music, sound design and recorded samples, stretched octaves,
swing and other timing feel, continuous controllers, and placement in space. Much
electronic, jazz and traditional practice depends on these, so the profile cannot yet
claim to hold all music. Proposals from people who know these traditions are needed most.
