# The goal of Open Music Core

**Stated by the founder, Arvin Nazari-moghaddam. Every change to this project is judged against this page.**

## In one sentence

An AI system has no ears. Open Music Core is the page that stands in their place: a
written score so complete that any AI system, reading it alone, performs the same
music as any other.

## The model: one score, two orchestras

An orchestra plays from parts written for each player, and a certain music sounds. A
second orchestra, in another city, plays from the same parts, and the same music sounds.
Nobody carried a recording from one to the other. The page was enough.

Open Music Core is meant to do this between AI systems. One system writes a piece. Any
other system, from any maker, reads the document and performs that piece: not something
like it, and not its own idea of it.

## What "the same" means

Two performances are the same music when, for every sound, they agree on:

| | Agreement asked |
| --- | --- |
| **when** it starts and ends | within a millisecond |
| **how high** it is, with every slide and vibrato | within one cent |
| **how strong** it is, and how that changes inside the note | within one level in 127 |
| **which instrument** plays it, and how it is struck or bowed | the same name and technique |

These are the result of fixed rules, not of taste. The rules are in the
[production profile](PRODUCTION.md), and what they produce is called the performance
plan. **Two systems speak the same language if they reach the same plan from the same
score.**

This is stricter than notation for people. A human score says "fast", "A" and "softly",
and every conductor reads them a little differently. Here the tempo, the frequency and
the level are numbers.

## What stays with the performer

Two orchestras do not have the same violins. In the same way, the **colour of each
instrument** belongs to the system that performs. The standard names the instrument and
the technique; it does not fix the waveform.

Where a score leaves a passage open on purpose, for a solo, what is played there also
belongs to the performer, inside limits the score states exactly.

Nothing else is left open. Whatever a system would have to guess is a defect of the
score or of this standard.

## Who it is for

It is written for AI systems to read and write. People can read it, and ordinary
software can use it, but where a choice must be made between what is convenient for a
person and what is exact for a machine, exactness comes first.

Success is therefore measured with AI systems: given only the text of the standard,

1. can a system write a correct score;
2. do different systems reach the same plan from one score;
3. can a system build its own working implementation from the text;
4. can a system find and use the standard without a person's help.

The [cross-model tests](benchmark/crossmodel/README.md) measure the first two. The
third and fourth are not yet tested.

## For all music

Letters, twelve equal steps and bars are one tradition's way of writing. The standard
takes none of them as the default. A pitch may be a degree of any scale with its own
tuning; time may have bars, none, or different bars in each voice; a drum is written by
its strokes. If a music cannot be written exactly, that is a gap to close, never a
reason to write it as its nearest Western likeness.

## What it is not

- **Not a recording, and not a way to copy one.** A finished audio file, with a
  singer's voice and real instruments, holds far more than any score. The only exact
  copy of a recording is the recording. Music has to be written in this language to be
  performed alike from it.
- **Not a sound model.** It makes no audio. It tells systems that make audio what to play.
- **Not a format for printing.** Layout and engraving are left to formats made for them.
- **Not a judgement of music.** Harmony, emotion and quality are readings, kept apart
  from the facts and signed by whoever made them.

## Where it stands

A draft, with one reference implementation and no outside users. In a
[first test](benchmark/crossmodel/results/2026-12-21/README.md), systems from several
makers wrote correct scores and reached the same frequencies and times from the text
alone, and found twelve places where the text was unclear. The aim above is not yet met;
it is the measure of how far there is to go:

- sung words and sound that is not made of notes cannot yet be written;
- only the reference program can turn a score into sound, and only as plain test tones;
- no system has yet built its own implementation from the text.

A version 1.0 needs two independent implementations that pass the conformance files.
