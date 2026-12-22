# Cross-model test

**Question:** do different AI systems, given only the text of the standard, reach the
same performance from the same score, and can they write a score others can perform?
This is the claim Open Music Core makes, and it is not yet shown.

## How to run it

1. Start a new conversation with a model and give it
   [`page-for-models.md`](page-for-models.md) whole, with no other words.
2. Save its reply, unchanged, as a text file in `results/DATE/NAME.txt`.
3. Run `python benchmark/crossmodel/check.py results/DATE/NAME.txt`.

Do not help the model, correct it or let it try again; note it if you did. Record
whether it could run code. A system that runs code and one that reasons unaided are
both worth testing, and their results are not comparable.

## What is in it

The page now holds the second round:

- Three scores to perform: swung eighths with a swell, an accent, a staccato note and a
  curve of level; two scales with their own tunings beside letters with a narrowed
  octave, a glide with vibrato, and two fermatas that end together; and a score with
  open passages, a change of tempo and a tonic chosen by letter.
- One score to write from a description in words, with swing, a stated form, an open
  passage and a swell inside a note.
- One open passage to fill within its limits.

The pieces of the first round are kept with its results.

The page holds [SPEC.md](../../SPEC.md), [PRODUCTION.md](../../PRODUCTION.md) and the
[rules for extensions](../../extensions/README.md) whole and unchanged. It is built by
`build.py`, and a test fails if it falls behind them. `expected.json` comes from the
reference program; the values of each piece were also checked by hand.

## Reading the result

A sound agrees if its times are within a millisecond, its frequencies within a cent
and its levels within one. Where models agree with each other and not with the
reference program, the program or the text is at fault. Each model is also asked where
the text was unclear; those remarks are recorded with the scores.

## Results

- [21 December 2026](results/2026-12-21/README.md): six systems. Five wrote a correct score; four matched every frequency of the piece with unfamiliar tunings; the text proved unclear in twelve places, which were then corrected. Not all six were independent.

The page and the checker have changed since, so the replies of that round cannot be scored again with today's checker; the report made for each at the time is stored beside it.
