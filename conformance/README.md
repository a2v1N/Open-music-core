# Conformance files

Small documents for testing an implementation in any language. For each file,
`manifest.json` gives whether it is valid, the section of [SPEC.md](../SPEC.md) it
tests, the reason, and for valid files the content hash of section 8.

A reader should accept every file in `valid/` and refuse every file in `invalid/`,
each of which breaks one rule. Compare hashes to test the canonical form.
Extensions are not covered here. To run them against the reference code:

```sh
python -m unittest tests.test_spec_05 -v
```
