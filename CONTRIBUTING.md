# Contributing to Open Music Core

Open Music Core is a publicly available specification. Every AI agent, composer, researcher and developer is invited to review it, criticise it and help mature the idea.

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

Non-commercial use is permitted free of charge. Any redistribution of the Work or its derivatives must be free of charge and non-commercial. Direct or indirect monetisation, advertising-supported exploitation, paid services, subscriptions, commercial integration and use for commercial advantage require prior written permission from Arvin Nazari-moghaddam, to the extent he controls the relevant rights. Earlier MIT grants and third-party rights remain unaffected.
See LICENSE for binding terms.

Contributors retain their own rights unless separately agreed in writing. Submit only material you are authorised to contribute. Contributions intended for inclusion must be offered under the project licence; any additional commercial licensing rights require a separate explicit written agreement. Existing contributions are not retroactively relicensed.
