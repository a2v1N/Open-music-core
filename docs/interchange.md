# OMC 0.4 reference interchange profile 0.3

Profile revision 0.3 expands MusicXML repeats and numbered endings, keeps grace
notes in an optional extension, and accepts differing mode labels under one key
signature. MIDI mapping is unchanged.

Profile revision 0.2 improves independent-reader compatibility. A 0.1 reader
may interpret newly labelled spacing rests as explicit score rests; use the
0.2 reader for 0.2 output. The 0.2 reader still accepts 0.1 forward-based output.

This is an experimental implementation, not a new core version, normative
extension registry entry, complete MIDI/MusicXML implementation, or claim of
lossless exchange with every score editor. The 0.4 schema and validator remain
authoritative. Imports are validated against both schema and semantic rules.
Converters use only the Python standard library in addition to the existing
validator's dependency.

## Commands

Python 3.10+; install `python -m pip install -r requirements.txt` first.

```sh
python omc_convert.py midi-export examples/example-phrase-0.4.omc.json phrase.mid
python omc_convert.py midi-import phrase.mid phrase-midi.omc.json
python omc_convert.py musicxml-export examples/example-phrase-0.4.omc.json phrase.musicxml
python omc_convert.py musicxml-import phrase.musicxml phrase-xml.omc.json
python omc_validate.py phrase-midi.omc.json
python omc_validate.py phrase-xml.omc.json
python -m unittest discover -s tests -p 'test_*.py' -v
```

Each command produces a compatibility report at `OUTPUT.loss.json` (or choose
`--report PATH`). Existing files are protected unless `--force` is supplied.
The source, result and report must be different paths. Invalid or unsupported
input exits nonzero; conversion is completed before any output is written.
The output and report are individually atomically replaced, not a two-file
transaction. On failure do not treat an old output or orphan report as a new
successful conversion.

## Supported musical meaning

| Property | Standard MIDI File | MusicXML |
| --- | --- | --- |
| Format | SMF 0/1 PPQ import; SMF 1 export | UTF-8 uncompressed score-partwise; 4.0 export |
| Onsets and durations | Exact on integer tick grid (PPQ at most 32767) | Exact rational durations/divisions; export grid at most 1000000 |
| Pitch | Discrete note numbers 0–127; deterministic sharp spelling on import | Written pitch, octave 0–9 and finite-decimal semitone alteration |
| Rests | No explicit rests; gaps remain | Explicit rests; long rests may be split at barlines |
| Polyphony | Voices by track/channel; separate pitched export channels | Parts and voices, overlapping lanes, chords and backup/forward |
| Tempo | Quarter BPM derived from integer microseconds per quarter; quantisation disclosed | Quarter BPM, simple metronome markings or playback tempo; decimal quantisation disclosed |
| Meter | Simple numerator and power-of-two denominator | Simple meter; implicit partial measures and change markers |
| Key | Traditional fifths, major/minor | Traditional fifths, major/minor |
| Percussion | Channel 10 convention, explicit MIDI note number | Unpitched sound retained via instrument name when possible |
| Original IDs, analysis, rendering | Not normative in either target; regeneration/loss reported | Not normative in either target; regeneration/loss reported |

Time grids are computed from rational denominators: no rounding of event onset
or duration. Unrepresentable grids or pitches fail rather than change notes
silently. For tempo only, representational quantisation is allowed and disclosed.
Tempo beat units are normalised to quarter-note BPM. OMC voice grouping may
change when target lanes are assigned; original identifiers are not hidden in
private chunks.

For example, an E with `alter: [-1, 2]` retains the exact written quarter-tone
flat as MusicXML `<alter>-0.5</alter>`. The MIDI discrete-note profile rejects it.
The original example's 90 quarter BPM cannot be stored exactly as an integer
microseconds-per-quarter MIDI tempo; its note tick times remain exact.

### MIDI limits

The core maps note-number pitch, not a physical tuning or a rendered performance.
There are at most 15 pitched export voice groups, plus conventional percussion
channel 10. Unpitched events require an explicit `midi-percussion:NN` sound,
with NN in 0–127. No program/instrument is guessed. Pitch bends, sustain and
other note-lifetime-affecting controllers handled by the rejection policy,
ambiguous overlapping equal notes, SMPTE and format 2 are rejected. Other
controller/channel metadata, SysEx, tuning, program data, release velocity,
track metadata and explicit rest identities are not preserved; notices disclose
unmapped messages. This profile is not an MPE, MIDI 2.0 or faithful performance
reproduction specification. Import groups notes by track and MIDI channel;
source tracks without notes are not represented as voices.

### MusicXML limits

A linear score-time profile, not a playback engine or engraving converter.
Parts must have aligned measure counts. Durations are read from divisions, not
inferred from graphical note type. MusicXML export cuts pitched/unpitched events
at measure boundaries with ties; import joins contiguous ties. Long explicit
rests may become separate rest events. Each exported part/voice lane has a
complete measure span. Gaps are encoded as MusicXML rests with
`print-object="no"` and reserved unique IDs of the form
`omc-spacer-P<number>-M<number>-V<number>-N<number>`. The profile re-importer
recognises only these labelled hidden plain rests as gaps; other hidden rests
remain explicit musical rests. If an editor strips those IDs, hidden rests
may re-import as explicit rest events. No source event identity is embedded.

Explicit partial-measure flags drive alignment; for non-final, unmarked measures
with the same positive written span shorter than the nominal meter across all
parts, use that agreed span and issue `partial-measure-inferred`. When spans
are empty or disagree and the maximum is shorter than nominal, pad to nominal
and issue `measure-padding-inferred`. These are documented inferences, not a
claim that every underspecified score has a unique interpretation.
When parts share a key signature but label its mode differently, the fifths are
kept, the mode is omitted and `key-mode-conflict` is reported. Different
signatures in different parts are still rejected.
Output does not infer graphical notation
types, tuplets, articulation, lyrics, dynamics or score layout. Note duration
remains precise even when display notation is not defined.

### Repeats and endings

Core time is linear, so import writes repeated passages out and reports
`repeats-expanded`; the signs themselves are not kept. A backward repeat returns
to the nearest forward repeat, or to the end of the previous repeated section,
or to the start. `times` and numbered endings (`1`, `1, 2`, `1-3`) are followed;
an unbracketed final ending is accepted. Meter, tempo and key return to their
written state after a jump. A tie cannot cross a jump: it ends there, and a note
tied into the new passage sounds again, both with notices.

Repeats inside a measure, endings that miss or duplicate a pass, more than 32
passes and parts with different repeat signs are rejected. Da capo and dal segno
are rejected whether given as playback attributes or as recognisable text.

### Grace and cue notes

A grace note has no measured duration, so it cannot be a core event without
inventing one. Import keeps grace notes in `omc.grace/0.1` (below) and MusicXML
export writes them back. Cue notes are not sounded by the part that shows them:
their time is kept, the notes are dropped with a notice.

Compressed MusicXML, score-timewise, non-UTF-8 input, nontraditional keys,
composite/unmeasured meter, playback jumps (da capo, dal segno, coda) and
nonzero transposition are outside this profile. Convert to a linear concert-pitch
score first. Alterations must have an exact decimal representation on export
(at most 18 decimal places); OMC octave -1 is outside the MusicXML range.
Export and import have a 10000-measure limit; export also limits each part to
100000 lane-measure combinations. Certain performance directions,
ornaments and score metadata are omitted with notices. The importer checks its
supported subset; it is not a general MusicXML XSD validator.

## Compatibility report

The report has profile, source and target identifiers, counts by category and
a list of notices with stable codes, category, descriptive location and detail.
Locations may contain event/voice identifiers rather than JSON array indices.

- **loss**: information could not be represented in the target or was not retained.
- **inference**: a deterministic default/interpretation was chosen, including
  initial 4/4, 120 quarter BPM when missing, MIDI velocity 80, or pitch spelling.
- **normalisation**: representation changed, e.g. regenerated IDs or beat unit.

Review notices before treating an imported file as equivalent to its source.
Round-trip equality is scoped to supported musical facts, not byte equality,
original identity, all metadata, exact instrument sound or engraving.

## Proposed optional extension: omc.midi/0.1

```json
{
  "extensions": {
    "omc.midi/0.1": {
      "events": {
        "e1": { "velocity": 97 }
      }
    }
  }
}
```

MIDI note-on velocity is a performance parameter, not a second source of pitch,
notation or timing. It belongs in an optional extension. The reference profile
reads integer velocities 1–127 keyed by current event ID; imports populate
this extension using regenerated IDs. This is a provisional mapping, not a
registered extension. Unrecognised extension data is not embedded in the
exchange format. The OMC core still fully determines event structure.

## Proposed optional extension: omc.grace/0.1

```json
{
  "extensions": {
    "omc.grace/0.1": {
      "groups": [
        {
          "before": "e12",
          "voice": "p1:v1",
          "at": [8, 1],
          "notes": [
            { "pitches": [{ "step": "D", "octave": 5 }], "slash": true, "type": "eighth" }
          ]
        }
      ]
    }
  }
}
```

Each group precedes the sounding event named by `before`. `notes` are in playing
order; several `pitches` form a chord. `slash` and the written `type` are
optional. `before` is absent when no event follows. `at` is the written position,
for information: it differs from the event's onset when the grace notes were
written before a barline or rest. How long grace notes last is a performance
decision and is deliberately not stored. Like the MIDI extension this is
provisional, and the core remains complete without it.

## Validation and further work

The regression suite exercises both directions, exact rational tuplets, chords,
rests, microtones, percussion, tie chains, independent SMF running-status bytes,
historical MusicXML reviewer fixtures, CLI sidecars and failures. A converter
round trip is useful but does not alone establish external conformance. An independent MusicXML 4.0 XSD gate now validates exported scores (see
[MusicXML validation](musicxml-xsd-validation.md)). It does not establish broad
DAW/notation-editor interoperability. A second [independent reader gate](independent-reader-validation.md)
checks Music21 and Mido with synthetic cases, historical files, three packaged
Bach chorales and scoped expected rejections.
[A survey script](../tests/corpus_import_survey.py) imports the 585 partwise scores
packaged with Music21 9.7.1: profile 0.3 accepts 484 (83%), profile 0.2 accepted
193 (33%). Most are Bach chorales, 406 of 410; of the other 175 scores 78 (45%)
are accepted. Acceptance is not proof of correct reading. Differing signatures
between parts, transposing parts and irregular ties are the main remaining
reasons for rejection. A broader repertoire, independent editor/DAW checks, instrument mapping, tuning profiles,
MIDI performance fidelity, canonical serialization and resource limits for
untrusted large files remain future work.

Format references: [Standard MIDI Files](https://midi.org/standard-midi-files)
and [MusicXML 4.0](https://www.w3.org/2021/06/musicxml40/).
