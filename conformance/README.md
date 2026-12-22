# Conformance files

Small documents for testing an implementation in any language. For each file,
`manifest.json` gives whether it is valid, the section of [SPEC.md](../SPEC.md) it
tests, the reason, and for valid files the content hash of section 8.

A reader should accept every file in `valid/` and refuse every file in `invalid/`,
each of which breaks one rule. Compare hashes to test the canonical form.
The folder `0.6` is current; `0.5` stays as published. Extensions are not covered in
either. The folder `production` holds scores and expected plans for the [production profile](../PRODUCTION.md). The folder `code` holds texts in the
[text form](../docs/code.md): valid ones with the content hash each compiles to, and
invalid ones with the line of the mistake. To run them against the reference code:

```sh
python -m unittest tests.test_spec_06 tests.test_production tests.test_language_2 -v
```
