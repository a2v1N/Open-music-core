# Can agents actually read OMC better?

Open Music Core claims to help AI agents understand music without hearing it.
This benchmark tests that claim against ABC notation and MusicXML. **No model
results have been recorded yet.** Until they are, the claim is a hypothesis.

## Method

- Pieces are generated at random (two voices, six bars, mixed meters, key
  signatures, accidentals and rests), so no model can have seen them.
- Each piece is written in all three formats and gets the same eight questions:
  pitch, count, onset, what sounds at a moment, interval, range, bar, rests.
- Answers come from the generator's own note list, not from a converter.
- Every format gets a one-paragraph explanation of its conventions.

## Run it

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

## Limits

- Short, synthetic music only: no lyrics, dynamics, microtones or long scores.
- OMC text here is compact, with one event per line. It is still about six times
  longer than ABC for the same music, which costs tokens on long scores.
- The MusicXML comes from this project's exporter, which omits engraving. Files
  from notation programs are usually longer.
- Reading facts is not musical judgement. Analysis and composition need their
  own tests.
