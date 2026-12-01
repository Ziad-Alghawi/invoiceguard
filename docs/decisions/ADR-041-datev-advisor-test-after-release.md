# ADR-041: The DATEV import by a tax advisor comes after v2.0.0

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

PLAN v2.0 phase P5 lists one real DATEV import by a tax advisor, with a note on what worked and what did not.
The export is a DATEV-style `EXTF` file built from DATEV's public format description (ADR-013). No advisor has
been found yet, and the release does not depend on code that is still open: the export is tested against golden
files and says in the README that it is not certified.

## Decision

v2.0.0 is released without the advisor's import. The check becomes a follow-up for v2.0.1: one advisor imports a
file exported from the demo data, and the result (what worked, what did not, fixes) is written to
`docs/status.md` and, if the format changes, an amendment to ADR-013.

Until then the limit stays in the README (English and German), in `docs/reference.md` and in the release notes:
**the DATEV export has not been tested by a tax advisor.**

## Alternatives

- **Hold the release until the import is done:** keeps the PLAN as written, but the date depends on a person
  outside the project.
- **Drop the item:** hides the largest open risk of the export.

## Consequences

- A user may find that DATEV rejects the file or reads an account or tax key differently. The fix is a format
  change, and the file is not used for postings without a check by the advisor.
- Gate 5 is met without this item; PLAN section 11 is changed by this ADR for P5 only.
