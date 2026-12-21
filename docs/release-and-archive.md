# Release and archival procedure

Open Music Core uses versioned draft specifications. At the time of this
procedure, the current core draft is 0.4 and the experimental reference
interchange profile is 0.2. Version identifiers are not a promise of a
stable release or complete interoperability.

## Prepare an official snapshot

1. Select an exact reviewed commit on the canonical repository's main
   branch. Confirm that the conformance checks pass for that revision.
2. Check that the proposed tag has not already been used. Record the full
   commit identifier, core version, interchange profile, changelog and known
   limitations in the release notes.
3. Validate [the citation metadata](../CITATION.cff). Confirm the creators,
   contributor credits, version, repository URL and licence. Update a
   release date only when the real date is known.
4. Have the authorised maintainer publish the official GitHub release,
   clearly describing its status as an experimental draft specification.
   Do not retag or silently replace an already archived revision.

## Archive with a persistent identifier

The maintainer may connect the canonical GitHub repository to
[Zenodo](https://zenodo.org/) through its GitHub integration before
publishing a release. See the official
[GitHub archiving guide](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content).

Verify that the selected release type is supported by the archive
integration, that no confidential files or credentials are included, and
that the archive contains the expected source and licensing files.
Following publication, confirm the record's creators, release version,
date and matching files, and check that its version-specific DOI resolves.
Add the verified DOI and record URL to the citation metadata or release
notes, distinguishing a version DOI from a record covering multiple
versions if both exist. Until a record is actually published and verified,
do not claim a DOI or invent one.

Keep past release records and their source revisions accessible. An
archive date and persistent identifier support provenance and citation;
they do not themselves register intellectual property, certify ownership
of every contribution or establish patent or trademark rights.
