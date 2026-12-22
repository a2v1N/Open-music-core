# Open Music Core: a test for AI systems

You are taking part in a test of a written standard for music, not of yourself. The
standard is given in full below, after three scores and three tasks.
Work only from the text on this page. Where the text seems unclear or seems to allow
two readings, choose one, and say so under `unclear` in your answer: those remarks
are the most useful result of this test.

## Task 1: perform three scores

For each of the three scores under "Scores", work out the performance plan defined
in section 3 of the production profile: an entry for every sound, with the members that
section names. Leave out `voice`, `instrument` and `techniques`. Give times to at least
four decimal places and frequencies to at least three.

For piece-3, which has open passages, also give the `open` list that section describes.
Do not fill the passages in this task.

## Task 2: write a score

Write one Open Music Core 0.6 document, production-ready, for this piece:

> The id is `written` and the title is "Second test piece". There are two voices: `sax`,
> an alto saxophone, and `drum`, which is percussion. The reference pitch is A4 = 440 Hz.
> The meter is 4/4 and the tempo is 120 quarter notes a minute throughout. The piece
> is 16 quarter notes long.
>
> The sax is `mf` from the start and plays, one after another from position 0: C4 for
> 1/2, E4 for 1/2, G4 for 1, A4 for 2, G4 for 1/2, E4 for 1/2, and C4 for 3 with an
> accent. The A4 swells inside the note: its level is raised by 0 at its start, by 16
> one quarter note later, and lowered by 8 at its end. From position 0 to position 8 the
> sax swings its eighth notes, the first of each pair lasting three halves of the second.
>
> The drum is `p` from the start and plays quarter notes from position 0 to position 16:
> in every bar `ride-cymbal`, `ride-cymbal`, `snare-drum`, `ride-cymbal`.
>
> The maker states this form: a section with the id `a`, named "Theme", from 0 to 8; and
> a section with the id `b`, named "Answer", from 8 to 16, which brings back `a` in a
> varied form.
>
> From position 8 to 16 the sax is left to the performer, in a passage with the id
> `reply` and the instruction "Answer the theme in your own way." Nothing it plays may
> sound below C4 or above C5.

## Task 3: improvise within limits

Take piece-3 and fill its open passage `solo`, and only that one, as section 2.5 of the
production profile describes. Invent at least four notes. Return the whole document as
it stands after you have filled the passage.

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
  "open": { "piece-3": [ ] },
  "document": { "spec": "open-music-core/0.6" },
  "played": { "spec": "open-music-core/0.6" },
  "unclear": [ "each place where the standard was unclear to you, and the reading you chose" ]
}
```

