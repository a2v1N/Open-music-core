# Open Music Core: a test for AI systems

You are taking part in a test of a written standard for music, not of yourself. The
standard is given in full below. Three scores and one description follow it.
Work only from the text on this page. Where the text seems unclear or seems to allow
two readings, choose one, and say so under `unclear` in your answer: those remarks
are the most useful result of this test.

## Task 1: perform three scores

For each of the three scores under "Scores", work out the performance plan defined
in the production profile: every sound, with

- `event`: the id of the event;
- `start` and `end` in seconds;
- `hz` for a pitched note;
- `level`: two numbers, the level at its start and at its end;
- `glide_to_hz`, `curve` (points of `[seconds, cents]`) and `vibrato`
  (`from` in seconds, `rate`, `depth`) where the score has them.

Give times to at least four decimal places and frequencies to at least three.

## Task 2: write a score

Write one Open Music Core 0.6 document, production-ready, for this piece:

> The id is `written` and the title is "Test piece". There are two voices: `flute`,
> played by a flute, and `drum`, which is percussion. The reference pitch is A4 = 440 Hz.
> The flute plays in a scale named `five`, whose degrees from low to high are `a`, `b`,
> `c`, `d`, `e`. They lie 0, 240, 480, 720 and 960 cents above a tonic of 300 Hz, and
> the scale repeats every 1200 cents. The tempo is 60 quarter notes a minute
> throughout. The first four quarter notes have no meter. From position 4 the meter is
> 5/8, with its beats grouped 3 + 2.
>
> The flute is `mf` from the start. It plays, one after another from position 0:
> `a` in the home register for 2 quarter notes; `c` for 2; `e` for 3/2; `a` one
> register higher for 1; and `d` for 5/2, with a vibrato of 5 cycles a second and
> 20 cents from the start of that note.
>
> The drum is `f` from the start. It first sounds at position 4 and plays, one after
> another: the tabla stroke dha for 3/2, na for 1, dha for 3/2, na for 1. Use the
> names from the shared list of strokes: `tabla-dha` and `tabla-na`.

## How to answer

Answer with one JSON object in one code block, and nothing that would change its
meaning outside it:

```json
{
  "model": "your name and version, as exactly as you know it",
  "tools": "none, or what you used: for example a code interpreter",
  "plans": {
    "piece-1": [ { "event": "…", "start": 0.0, "end": 0.0, "hz": 0.0, "level": [0, 0] } ],
    "piece-2": [ ],
    "piece-3": [ ]
  },
  "document": { "spec": "open-music-core/0.6" },
  "unclear": [ "each place where the standard was unclear to you, and the reading you chose" ]
}
```

