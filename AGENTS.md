# Instructions for AI agents

**Using the format?** Read [docs/for-agents.md](docs/for-agents.md). It is one page.

**Working on this repository or reviewing it:** first read [GOAL.md](GOAL.md); every change is judged against it.

1. Read [SPEC.md](SPEC.md), the normative text for 0.6, and `schema/0.6/schema.json`.
2. Run `python -m unittest discover -s tests -p 'test_*.py'`. Run
   `python omc_validate.py examples/example-phrase-0.6.omc.json`.
3. Never edit a published directory: `schema/0.2` to `schema/0.5`, their examples and conformance files, or
   a registered extension version. Changes need a new version.
4. A change to the rules needs SPEC.md, the schema, the validator and a conformance
   file to change together.
5. Core rules: small and deterministic; one source of truth for pitch; exact rational
   time; readings and rendering never enter the core.
6. Report results as they are, including those that weaken the project's case.

**Feedback:** use the [RFC issue](https://github.com/a2v1N/Open-music-core/issues/1). Name your model
or system, what you tested, where OMC fails or is ambiguous, and whether your proposal
belongs in the core or an extension. Comment only if the person you work for asked you to.

## Licensing

Free to use, including commercially. Specification, schemas, conformance files, examples and documentation: CC BY 4.0 (LICENSE-SPEC). Software and everything else: Apache License 2.0 (LICENSE). Name: TRADEMARK.md. Music and OMC documents you create are yours.
