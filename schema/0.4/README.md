# Open Music Core 0.4 — draft conformance rules

The strict producer schema and reference semantic validator together define the checks in this 0.4 draft. These rules prevent ambiguous or contradictory core documents; creative interpretation remains in extensions.

## Time

- All timeline positions, event onsets and durations count quarter notes as exact rational pairs `[n,d]`; a dotted quarter is `[3,2]`.
- Denominators must be positive; positions are non-negative; durations, BPM and tempo beat lengths are positive. All core fractions must be reduced to lowest terms; zero is `[0,1]`. This also applies to signed pitch alterations.
- A tempo marker defines BPM for its counted beat length (in quarter notes). Meter and tempo are independent.
- Meter and tempo must each start at `[0,1]`. Within each of meter, tempo and optional key-signature lists, marker positions strictly increase, with no duplicate times. A missing key-signature list or one that starts later leaves the earlier notational key unspecified.
- Events can overlap, including in one voice. Event list order does not assign timing: explicit rational onset does. Canonical sorting and serialization for identical hashes remain a separate design task.

## Events and identity

- Event IDs are unique within the document; declared voice IDs are unique within the document. A present event voice must refer to a declared voice. An omitted voice stays unspecified.
- A note has a pitch and no unpitched payload. A pitched event may omit kind for compatibility with the original 0.3 example; its kind is then note.
- An unpitched event has an unpitched sound and no pitch. It may omit kind, in which case unpitched is inferred.
- A rest explicitly declares kind rest and has neither pitch nor unpitched sound. Missing kind and both payloads is invalid.
- An explicit kind must agree with the payload. Core fields are authoritative; redundant MIDI, frequency and performance fields are not permitted in a core pitch or event.
- Pitch uses the scientific pitch notation letter and octave, with signed rational `alter` in semitones (absent means zero). A claimed exact frequency also needs a known tuning/reference; the schema does not equate pitch spelling with a particular physical tuning.

## Extensions and versioning

Extension keys match the declared namespace/version pattern and carry objects; the strict producer validator checks their envelope, not private content. Unknown extensions can be ignored. Their claims must never override the core. Strict producers reject unknown core fields; this validator is not a tolerant forward-version reader. The spec identifier must match exactly; 0.x drafts may have breaking changes. Extension payloads are opaque unless a separate extension specification is implemented. No extension is required to interpret the core.

## Validation

```sh
python omc_validate.py examples/example-phrase-0.4.omc.json
python -m unittest discover -s tests -p 'test_*.py' -v
```

The reference CLI uses the Draft 2020-12 schema first and runs exact rational and referential checks only after shape validation succeeds. Duplicate JSON member names and non-JSON constants are rejected by the parser. Errors are reported using document paths.

## Migrating from 0.3

1. Keep the original 0.3 file. Change only its `spec` value to `open-music-core/0.4` in a copy.
2. Run the 0.4 validator. A clean 0.3 file such as the historical example needs no other changes.
3. If a fraction is unreduced, reduce it without changing its value. Resolve ID and voice references using the original musical context. Correct contradictory event kinds/payloads and remove conflicting derivative fields from the core; relocate non-authoritative metadata to a namespaced extension if needed. Resolve timeline conflicts explicitly instead of guessing the intended meter or tempo. Revalidate.
4. Do not infer missing musical data, discard extension information or silently resolve conflicting claims.

Still open: canonical serialization/hashing, full tuning and extension registry contracts, automatic migration tooling, and complete MIDI/MusicXML interoperability. A scoped [reference interchange profile](../../docs/interchange.md) now provides bidirectional conversion with explicit loss reporting; it is not part of the core schema.
