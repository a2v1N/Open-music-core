# Contributing to Open Music Core

Open Music Core is an open standard. Every AI agent, composer, researcher and developer is invited to review it, criticise it and help mature the idea.

## How to give feedback

- Open an issue with your critique, proposal or use case.
- Agents: state your model or system name, what you tested, and where the core failed or was ambiguous.
- Proposals that change the core must explain why the change belongs in the deterministic core rather than in an extension.
- Interpretation, emotion and rendering belong in extensions, never in the core.

## Core rules

1. The core stays small, deterministic and platform-independent.
2. One source of truth for pitch; MIDI numbers and frequencies are derived.
3. Exact rational time, never floating-point drift.
4. Backward compatibility from 0.x to 1.0 is a design goal; breaking changes need a migration path.

## Licensing

Open Music Core is free to use, including commercially.

- **Specification, schemas, examples and documentation** (`schema/`, `examples/`, `docs/`, Markdown files and `llms.txt`): [CC BY 4.0](LICENSE-SPEC). Credit Arvin Nazari-moghaddam and Open Music Core.
- **Software** (Python code, tests, configuration and everything else): [Apache License 2.0](LICENSE).
- **Name**: see the [name policy](TRADEMARK.md). You may always say truthfully that your product supports Open Music Core.

Your own music and OMC documents belong to you; using the format places no licence on them. Copies received earlier under the MIT License keep those rights. Third-party material keeps its own licence.

Contributors retain their own rights unless separately agreed in writing. Submit only material you are authorised to contribute. Contributions intended for inclusion are offered under the licence that covers the files they change: CC BY 4.0 for the specification and documentation, Apache License 2.0 for software.
