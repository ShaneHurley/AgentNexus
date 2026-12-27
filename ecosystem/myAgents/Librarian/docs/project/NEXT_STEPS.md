# Release follow-up (0.3.2)

1. A separate reviewer from another model family repeats the clean install and checks on the frozen archives.
2. Decide whether to redesign the database to meet the first scan and catalog limits, or accept them for this release.
3. Run an upgrade test from the `0.2.2`–`0.2.4` release ZIPs, if those ZIPs become available.
4. An independent reviewer, from a different model family than the builder, checks the exact shipped ZIP and decides GO or NO-GO.
5. Only after GO: the ten-task pilot on disposable copies. Pass needs 8 of 10 correct resumptions, one third less median time, 2 real reuse events, no obsolete approval and no false test assurance.
6. Later: signed provenance and SBOM, 100k-file scale parity, and a production operator identity and approval service.

Until then keep to supervised, read-only trials with filing and Office parsing off. Read `docs/MIGRATION_0.3.2.md` before upgrading, and take a backup first.
