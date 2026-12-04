# Hexide publishes a site — for what the records produce

**Released:** December 1, 2026

Hexide is four rules and a set of decision records: flat layers, data over code,
errors as values, one source of truth. The records are the product, and they
live in the repository where they are versioned and reviewed.

## What is new

The repository now publishes a static site alongside them:

- **Announcements** — changes to the architecture and its adoption, newest first
- **Reports** — date-stamped reports from adopting projects, when there are any
- **Diagrams** — layer and dependency diagrams, rendered as HTML

## Honest state

The ADRs and guideline stay in the repository — this site does not duplicate
them, because two copies of a decision record is exactly the failure the fourth
rule forbids. The reports and diagrams sections are empty until a project
publishes one.

## How it is built

Only sources are committed. Index pages are generated at deploy time by
`scripts/build-site.py`, so the site cannot drift from what is in git.
