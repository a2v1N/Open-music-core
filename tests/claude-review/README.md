# Open Music Core 0.2 review: tests and 0.3 sketch

Requires Python 3 with `jsonschema`, `mido` and `music21`. `REPO` is a checkout of Open-music-core.

    python3 t1_validate.py REPO            # schema meta-check, example, README Layer 1 note
    python3 t2_adversarial.py REPO         # 13 should-reject, 7 should-accept, 5 ambiguity probes
    python3 t3_roundtrip.py REPO out/      # OMC <-> MIDI, OMC -> MusicXML -> OMC
    python3 t4_proposal.py proposal/       # same cases against the 0.3 sketch + conformance checker

`proposal/` holds the 0.3 sketch schema and the example phrase rewritten for it.
`RFC-comment.md` is the review posted to issue #1.
