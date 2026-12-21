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


## Contribution rights and provenance

By submitting material for inclusion in the project, you confirm that you
have the right to submit it under the repository's [MIT licence](LICENSE).
You retain any copyright you own; submission does not assign it to the
maintainer. Keep existing copyright and licence notices intact. Identify
third-party material and its source, licence or permission, and do not
include material that cannot be distributed under the applicable terms.

If AI tools materially assisted a contribution, describe their role where
relevant to provenance or review. The submitting contributor is responsible
for checking the result, permissions and attribution. These expectations
apply to new submissions and do not retroactively change existing licences.

See [governance](GOVERNANCE.md), [project attribution](AUTHORS.md) and the
[name usage guidelines](NAME_USAGE.md).
