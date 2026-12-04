---
name: report
version: 0.1.0
description: Where a hexide review report is written, how it is named, the sources saved beside it, and the index.
---

# The hexide review report

`scripts/hexide_report.py` renders one review with sc-compose, using three templates in `templates/`:
- `summary-panel.xhtml.j2`: counts by kind, the exceptions applied, and what wasn't checked;
- `finding-panel.xhtml.j2`: one panel per finding, with its id, kind, rule, `file:line`, the quoted evidence, the reason and the fix. Each panel has a "Copy JSON" button and a "Copy Context" button;
- `report-page.xhtml.j2`: the page that holds the panels, with a reply line at the end.

Every panel and the page must parse as well-formed XML. Anything else is an error (`RENDER.NOT_WELL_FORMED`).

## Where it goes

The report goes to `reports_dir` in `.sc/hexide/settings.yaml`, relative to the repository root. The default is `site/reports/hexide`. `--out <dir>` writes it somewhere else.

```yaml
# .sc/hexide/settings.yaml
reports_dir: site/reports/hexide
```

## Names, sources, and the index

- Each report is named `YYYYMMDD-HHMMSS-review-<subject>` (UTC); a name already taken gets `-2`, `-3`, and so on.
- The review JSON is saved in `<name>/sources/review.json`. Commit the page and that folder together.
- The script adds one `<li>` at the top of the list in `<reports_dir>/index.html`, creating the file if needed, so the newest report comes first.

## Output

The script prints `{success, data, error}` and exits 0 when the report is written, or 2 on an error:

| Code | Cause |
|---|---|
| `REVIEW.INVALID` | The review isn't `hexide-review/1` or `hexide-review/2`, or a finding is missing a field or has an unknown kind |
| `DEPENDENCY.SC_COMPOSE` | sc-compose isn't on PATH |
| `DEPENDENCY.PYYAML` | The settings file exists but PyYAML isn't installed |
| `SETTINGS.INVALID` | The settings file isn't a mapping |
| `RENDER.FAILED` | sc-compose rejected a template |
| `RENDER.NOT_WELL_FORMED` | A rendered panel or page isn't well-formed |
| `INDEX.INVALID` | The existing index has no list |
| `SCRIPT.IO` | A file couldn't be read or written |
