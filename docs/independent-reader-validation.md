# Stage 2 — independent readers (profile 0.2)

> Written for OMC 0.4 and profile 0.2. The same gate now runs on OMC 0.5 imports. Since
> profile 0.4 the pedal case is a reported loss, not a rejection.

This milestone compares supported musical facts with two independently developed
readers, rather than relying on OMC round trips or XML syntax alone:
[Music21 9.7.1](https://pypi.org/project/music21/9.7.1/) and
[Mido 1.3.3](https://pypi.org/project/mido/1.3.3/). They are pinned test-only
dependencies. The 0.4 core schema and the optional MIDI velocity extension
remain unchanged.

## Reproduce

```sh
python -m pip install -r requirements.txt -r requirements-independent-test.txt
python tests/independent_readers_suite.py
python tests/musicxml_xsd_suite.py --schema-dir /tmp/musicxml-v4.0 --fetch
python -m unittest discover -s tests -p 'test_*.py' -v
```

The conformance job performs these checks on its exact source revision. The
reader suite uses deterministic test fixtures and pinned reader versions;
transitive dependencies are resolved for each Python version.

## Results

| Independent check | Compatible | Expected rejections |
| --- | ---: | ---: |
| MusicXML export read by Music21 (98 previous cases plus 10 additional 0.5-semitone variants) | 108 | 0 |
| Original 0.25-semitone alteration cases rejected by pinned Music21 | 0 | 10 |
| Historical MusicXML files | 2 | 0 |
| Music21-authored scores, including chords, rests and multiple parts | 10 | 0 |
| Bach chorales in the installed Music21 corpus | 3 | 0 |
| OMC-to-MIDI files decoded with Mido | 101 | 0 |
| Mido-authored files imported into OMC and re-exported (SMF 0/1) | 20 | 0 |
| Mido-authored pitch bend / sustain controls unsupported by OMC | 0 | 2 |
| **Total** | **244** | **12** |

These are 256 passing **expectations**, not 256 compatible files. The ten Music21
rejections are actual external-reader incompatibilities deliberately retained in
the report; the two MIDI rejections are intentional OMC profile boundaries.
The separate official XSD suite still accepts 112 valid XML documents and
rejects three negative controls. The base suite grows from 58 to 62 tests.

The Music21 checks compare sounding note onset/duration, written step/octave and
alteration, unpitched classification, explicit visible rest total (except the
three external corpus scores), meter, key and tempo. Ties are combined from
Music21's parsed objects by part, lane and pitch; using the generic stripTies
helper alone can conflate overlapping voices. For float values returned by
Music21, rational recovery is limited to the supported division grid and
checked against a small numerical tolerance (1e-9 quarter notes); printed BPM
may have disclosed decimal quantisation and float parsing tolerance (1e-8 BPM).
Mido independently decodes discrete note numbers, PPQ onsets/lengths, percussion
channel classification, note-on velocity, integer tempo, meter and key markers.
Missing initial tempo/meter is covered by the documented profile defaults.
The checks compare event multisets, not identical voice IDs or arbitrary
playback state; written MIDI spelling and unpitched instrument identity are
not independently established by these checks.

The real compositions are J. S. Bach chorales BWV 66.6, 269 and 347 from the
installed Music21 corpus. Only the installed files are read; no corpus music
is redistributed in the OMC repository. For the latter two, Music21 explicitly
expands repeats before export to the linear OMC profile. They are three real
classical pieces, **not** a broad corpus in other genres.

## Defects found and corrected

1. **Sparse/overlapping lanes:** Music21 discarded trailing MusicXML forwards in
   some parts and shortened measures, shifting subsequent notes. In addition,
   generic tie stripping can conflate voices. The MusicXML writer now fills
   complete voice-lane spans with silent, hidden, uniquely labelled MusicXML
   spacing rests. OMC re-import recognises its reserved plain-rest marker, not
   every invisible rest. This preserves onsets without inventing explicit core
   rests. Editor removal of the reserved labels can turn spacers into core rests
   on re-import; that is a compatibility boundary.
2. **Unmarked partial measures:** repeat-expanded Bach export contained shorter
   measures but lacked the implicit flag. The previous importer padded these
   to full nominal bars. It now uses a common positive shorter written span
   across aligned parts, with an inference notice; empty or differing spans
   are padded to nominal where necessary, also with a notice. This is an
   explicit interpretation policy for underspecified inputs.
3. **External-reader pitch limitation:** Music21 9.7.1 rejects the valid MusicXML
   alteration +0.25 semitone (25 cents). The official XSD and OMC support it,
   so no approximation or change to pitch is made. Separate 0.5-semitone
   variants, including koron, pass Music21. The ten original failures are tested
   as documented reader limits, not silently excluded or counted as compatible.

Sidecars identify profile 0.2 rather than 0.1 because the mapping behaviour
changes. The core remains OMC 0.4, and previous forward-based MusicXML is
still imported. A 0.1 converter may interpret the new hidden spacing rests as
explicit events. No new core fields or extension requirements were introduced.

## Remaining work

Independent score-editor/DAW import and re-export, wider licensed repertoire,
playback-jump and transposition profiles, tuned and performance MIDI,
arbitrary microtonal readers, engraving, audio playback, and provenance of
source arrangement/transforms remain open. This milestone does not certify
all music or tools and does not change OMC to satisfy one reader's limitations.
