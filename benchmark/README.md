# Can agents actually read OMC better?

These benchmarks ask whether language models handle OMC better than ABC notation and
MusicXML. **They do not show an advantage over MusicXML.** The project no longer
claims one. The documents tested were OMC 0.4.

| Test | Script | Status |
| --- | --- | --- |
| Reading facts from a score | `bench.py` | one run, below |
| Writing and editing whole scores | `edit.py` | one run, below |

## Results: reading, 21 December 2026

Forty questions, three Claude models, each format in a fresh context, one attempt:

| Model | OMC | ABC | MusicXML |
| --- | --- | --- | --- |
| Claude Opus | 40/40 | 40/40 | 40/40 |
| Claude Sonnet | 40/40 | 40/40 | 40/40 |
| Claude Haiku | 40/40 | 33/40 | 40/40 |
| Characters in the prompt | 31,288 | 4,863 | 54,949 |

- The larger models are at the ceiling, so this test cannot separate the formats for them.
- Five of the seven ABC errors are one repeated slip, rests counted in sixteenths
  instead of quarters. The other two ignore a flat in the key signature. OMC and
  MusicXML both state lengths and alterations explicitly.
- OMC needed 43% fewer characters than MusicXML and over six times more than ABC.

Limits: one run of five short pieces, one model family, chosen by family name
without recording exact versions. The models read the prompt from a file and were
told, not forced, to use no other tool. Answers and seed are in
[`results/2026-12-21-reading`](results/2026-12-21-reading).

## Results: writing and editing, 21 December 2026

Four tasks on eight-bar pieces, the same three models, one attempt each:

| Model | OMC | ABC | MusicXML |
| --- | --- | --- | --- |
| Claude Opus | 4/4 | 4/4 | 4/4 |
| Claude Sonnet | 4/4 | 4/4 | 4/4 |
| Claude Haiku | 4/4 | 3/4 | 4/4 |
| Characters written per answer | about 31,800 | about 1,400 | about 57,900 |

The one error was silent: a note a semitone too low, after an earlier accidental in the
same bar was forgotten. OMC and MusicXML state every alteration, so they avoid this kind
of slip. Twelve tasks per format can only reveal large differences. Models saved their
answers to a file. Answers and seed: [`results/2026-12-21-editing`](results/2026-12-21-editing).

**Together:** current models handle all three formats well on short pieces. Between OMC
and MusicXML, only length differed here, by about 45%. Long scores were not tested.

## Reading test: method

- Pieces are generated at random (two voices, six bars, mixed meters, key
  signatures, accidentals and rests), so no model can have seen them.
- Each piece is written in all three formats and gets the same eight questions:
  pitch, count, onset, what sounds at a moment, interval, range, bar, rests.
- Answers come from the generator's own note list, not from a converter.
- Every format gets a one-paragraph explanation of its conventions.

## Reading test: run it

```sh
python -m pip install -r requirements.txt
python benchmark/bench.py make run1              # 5 pieces, 40 questions
```

1. Give each file in `run1/prompts/` to a model in a **separate, new chat**, with
   tools and code execution off. Do not share `manifest.json`: its seed
   reproduces the answers.
2. Save each reply in `run1/` as `MODEL__omc.json`, `MODEL__abc.json` or
   `MODEL__musicxml.json`. Text around the JSON is fine.
3. Score:

```sh
python benchmark/bench.py score run1 run1/*__*.json
```

The report gives accuracy with 95% intervals, accuracy per skill, and a paired
sign test. Forty questions detect only large differences; use several models or
`--pieces 20` before drawing conclusions. Questions about one piece are not
fully independent, so treat p-values as a guide. Publish losses as well as wins.

## Writing and editing test

Reading is easy for strong models, so `edit.py` asks for whole scores back. Each
round has four tasks on eight-bar pieces: transpose a voice, replace a bar, swap
two bars, and write a piece from a plain description.

```sh
python benchmark/edit.py make run2
python benchmark/edit.py score run2 run2/*__*.txt    # replies named MODEL__FORMAT.txt
```

Every note is compared with the expected score. A task is **exact**, **rejected**
(the format's reader refuses it, so the error is noticed) or **silent** (it reads
fine but the music is wrong). OMC's case rests on more exact and fewer silent
results. The checks differ by nature: the ABC reader here also checks bar lengths,
which OMC does not store, and all enharmonic spellings count as correct.

## Limits

- Short, synthetic music only: no lyrics, dynamics, microtones or long scores.
- OMC text here is compact, with one event per line. It is still about six times
  longer than ABC for the same music, which costs tokens on long scores.
- The MusicXML comes from this project's exporter, which omits engraving. Files
  from notation programs are usually longer.
- Reading facts is not musical judgement. Analysis and composition need their
  own tests.

## Across models

The benchmarks above used models of one company. [crossmodel](crossmodel/README.md) is a test any model can take from one page: perform three scores and write one, from the text of the standard alone. A [first round](crossmodel/results/2026-12-21/README.md) with six systems is recorded.
