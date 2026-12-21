# MusicXML and MIDI interchange

Profile `omc-interchange/0.4`, written by `omc_convert.py`. This is a reference
implementation, not part of the standard. It reads OMC 0.4, 0.5 and 0.6 and writes 0.6.

```sh
python omc_convert.py musicxml-import score.mxl score.omc.json
python omc_convert.py musicxml-export score.omc.json score.musicxml
python omc_convert.py midi-import song.mid song.omc.json
python omc_convert.py midi-export song.omc.json song.mid
```

Every conversion also writes `OUTPUT.loss.json` (or `--report PATH`). Existing files
are kept unless you add `--force`. On failure nothing is written and the exit code is 1.

## The report

Each notice has a stable `code`, a location, an explanation and a category:

- **loss**: a fact was not carried over.
- **inference**: a missing fact was filled by a fixed rule, such as 4/4 or 120 bpm.
- **normalisation**: the same fact is written another way.

Notes and times are never rounded. If a pitch or time cannot be written exactly, the
conversion fails. Only a tempo may be rounded, with a notice. Read the report before
treating a converted file as equal to its source.

## What is carried

| Fact | MusicXML | MIDI (SMF 0 and 1) |
| --- | --- | --- |
| Position and length | exact | exact on the tick grid |
| Pitch | exact with spelling, microtones in finite decimals, octaves 0 to 9 | whole semitones 0 to 127; imported with sharps |
| Rests | yes | silence only |
| Voices and parts | yes; overlapping notes may be split into more voices | one voice per track and channel |
| Meter, pickups | yes | meter only |
| Key signature | yes, also per part | one for the whole file, major or minor |
| Tempo | in quarter notes per minute | in whole microseconds per quarter |
| Title, creators, rights, source | yes | no |
| Grace notes | `omc.grace/0.1` | no |
| Articulation, fermatas, lyrics, slurs, dynamics | `omc.notation/0.1` | no |
| Velocity | no | `omc.midi/0.1` |
| Percussion | instrument name | channel 10, as `midi-percussion:NN` |
| Ids, other extensions | no; new ids are made on import | no |

## MusicXML details

- `.mxl`, `.musicxml` and `.xml` in UTF-8, score-partwise.
- **Repeats and endings** are written out in playing order. Meter, tempo and key
  return to their written state after a jump. A tie or slur cannot cross a jump.
- **Da capo, dal segno, fine and coda** are written out from playback attributes and
  common wordings. On the return, repeats are not taken and only last endings are
  played. Where a minuet has no "Fine", the end is inferred from "Trio" or from the
  usual four repeated sections. Always check the `jump-expanded` notice.
- **Your own playing order:** `--play 1-28,1-55,29-55` replaces all written signs. Count
  measures from 1 at the first measure in the file, whatever numbers are printed.
- **A first ending with no written start** gets the length of the next ending
  (`ending-start-inferred`).
- **Transposing parts** become sounding pitch, and their key signature follows.
- **Pickups and split bars:** the meter is restated after an irregular bar, because
  in OMC every meter marker starts a bar.
- **Differing key signatures** are kept for the voices of each part. If parts only label
  the mode differently, the mode is omitted (`key-mode-conflict`).
- **Different meters or tempos at one time:** OMC has one of each. The first written is
  used for all, with a loss notice. Note positions stay exact.
- **Ties without a matching note** are dropped and both notes kept (`tie-unresolved`).
- **Cue notes** are dropped, since the part does not sound them. Their time is kept.
- **Bars of unequal length across parts** are padded to the meter
  (`measure-padding-inferred`). If all parts agree on a shorter bar, it is used
  (`partial-measure-inferred`).
- On export, silence is written as hidden rests with ids starting `omc-spacer-`, which
  the importer recognises.

Rejected: jumps described in words with no single reading, unless you give `--play`;
repeats inside a bar; endings that skip a pass; more than 32 passes; unmeasured or composite
meters; nontraditional keys; XML entities. Limits: 10,000 measures, 64 MB unpacked.

## MIDI details

- Pedals are reported as lost (`pedal`). Lengths are key presses, so the sound may last longer.
- Rejected: pitch bends, overlapping notes of the same pitch on a channel, controllers
  that cut sounding notes, SMPTE time, format 2. This is not a performance format.
- Export allows 15 pitched voices plus percussion, and uses velocity 80 where none is given.

## How it is tested

- [XSD gate](musicxml-xsd-validation.md): exports against the official MusicXML 4.0 schema.
- [Independent readers](independent-reader-validation.md): the same facts read by Music21 and Mido.
- `tests/corpus_import_survey.py`: imports the 585 partwise scores packaged with
  Music21 9.7.1.

| Survey | Accepted |
| --- | --- |
| Profile 0.2 | 193 (33%) |
| Profile 0.3 | 484 (83%) |
| Profile 0.4, first release | 565 (97%) |
| Profile 0.4 with jumps | 583 (99.7%): all 410 by Bach, 173 of 175 others |

The remaining two, a Beethoven and a Mozart movement, explain their repeats in a
sentence. Both convert with `--play`.

After the jumps were added, 208 of the accepted scores (all but Bach, plus every twelfth Bach file)
were exported and imported again. Every note, length, articulation, slur, dynamic mark
and bar start came back the same. A one-off comparison of pitches with Music21 on scores
without repeats agreed fully for 106 of 125. The rest differ mainly in how unmatched ties are
counted; not every difference was traced. MIDI import has not been surveyed on a large
collection.

## What staff formats cannot carry from 0.6

MusicXML and MIDI are built on letters and bars. On export, each of these is reported:

| In OMC | Written as | Notice |
| --- | --- | --- |
| a degree of a tuned scale | the nearest letter, with the exact difference as an alteration | `degree-names`; `degree-rounded` if the tonic is a frequency |
| a degree of an untuned scale | refused: its pitch is not known | error |
| music without meter | one bar as long as the passage | `free-meter` |
| a meter for some voices | dropped from the score; kept in that voice's own part from `omc_parts.py` | `meter-per-voice` |
| grouping of beats | dropped | `meter-groups` |
| curves, vibrato, stroke definitions, stretched octaves | not carried | `extension-not-exported` |

MIDI export refuses any pitch that is not one of its 128 notes, as before. Degrees can be
written on a staff only while the letters themselves are left at plain A4 = 440 Hz.
