# Design: hexide-review, its HTML report, and repo context in `.hexide/`

Status: design for Rand's approval, 1 Dec 2026. No code until it is approved. Names marked *(proposed)* are Rand's to decide.

Rand, 1 Dec 13:56 PT, verbatim: "we would also want a hexide-review agent which would return fenced json. the hexide-review should also involve sc-compose html report generation based on a series of xhtml panels that land in a folder specified in .sc/ directory (same pattern judge-jev and plan-anchor reports use based on 'sc-compose examples'). There should also be a place we can add repo specific information in .hexide/ folder where rules and exceptions can be written for both architect and review context. (i.e. sc-runtime hexide reviewer said to delete sc-runtime-sqlite because it was not used <-- wrong answer)."

## 1. The hexide-review agent

It is read-only and lives in this repository, because it uses neither ATM nor beads. It reviews one scope, which can be crates, paths, a PR or a plan, at one revision.

**Reads, in this order:**
1. the repo's `.hexide/` (section 3);
2. this repository's README defaults and the guidelines that apply;
3. the code at the given revision.

**Returns** exactly one fenced `json` block, with nothing outside it. Schema *(proposed name `hexide-review/1`)*:

```json
{
  "schema": "hexide-review/1",
  "repo": "randlee/sc-runtime",
  "revision": "<commit sha>",
  "scope": ["crates/sc-cron"],
  "context_read": [".hexide/context.md", ".hexide/exceptions.yaml"],
  "findings": [
    {
      "id": "F1",
      "kind": "violation | simplification | extensibility | question",
      "rule": "default 7 | guideline:deterministic-tests | ...",
      "file": "crates/sc-cron/src/monty_run.rs",
      "line": 389,
      "evidence": "the code, quoted exactly",
      "why": "in Hexide's standard terms",
      "fix": "the smallest change that fixes it",
      "exceptions_considered": ["X3"],
      "confidence": "high | medium | low"
    }
  ],
  "exceptions_applied": [{"id": "X3", "suppressed": "what it would have reported"}],
  "not_checked": ["what was out of reach, and why"]
}
```

**Rules for the reviewer:**
- An empty `findings` list is a valid result.
- A finding that proposes deleting something needs evidence that nothing uses it, checked across the consuming repositories named in `.hexide/context.md`, not only this repository. Unused inside a library or framework repo doesn't mean dead. This is the sc-runtime-sqlite mistake.
- A `simplification` finding is the first check from the architect role: code that needn't exist, guards against what a dependency already prevents, or a limit met by moving code elsewhere.
- No finding without a file, a line and quoted evidence. Every exception it applies is listed, so a suppression is never silent.

**Relation to hexide-bd's `hexide-reviewer`:** that agent files findings as beads. With this design, hexide-bd runs `hexide-review`, then turns its JSON into beads. That keeps one review core and one source of truth. Whether to rename or retire hexide-bd's agent is Rand's call.

## 2. The HTML report

This follows the pattern plan-anchor and judge-jev already use: sc-compose templates render a series of XHTML panels and a page. See judge-jev's `templates/quality-panels/` (#152) and plan-anchor's `references/html-reporting-guidelines.md`.

- **Templates (in this repo):**
  - `finding-panel.xhtml.j2`, one panel per finding;
  - `summary-panel.xhtml.j2`, with counts by kind and rule, the exceptions applied, and what wasn't checked;
  - `report-page.xhtml.j2`.

  A small render script *(proposed `hexide_report.py`)* takes the review JSON and renders it with sc-compose. Every panel must parse as well-formed XHTML.
- **Where reports go:** the `reports_dir` key in `.sc/hexide/settings.yaml` *(proposed)*, relative to `.sc/`'s parent. The default is `site/reports/hexide` *(proposed)*, the same shape as plan-anchor's `.sc/plan-anchor/settings.yaml`.
- **Naming and sources:**
  - Each report is named `YYYYMMDD-HHMMSS-review-<subject>`, with `-2`, `-3` added on a clash.
  - The review JSON is saved beside the page, in `<name>/sources/`.
  - The report is added as the newest entry in `<reports_dir>/index.html`.
- **Wording:**
  - The header carries the title, "Generated: … UTC", the revision and the scope.
  - Agent text is labelled "written by the hexide-review agent".
  - Each panel has a "Copy JSON" and a "Copy Context" button.
  - The page ends with the reply line "Reply e.g.: accept F1-F4, reject F5, change F6 to: <text>".
- **Test:** render a fixed review JSON, check it is well-formed, and check every finding has a panel. No model call is needed.

## 3. Repo context in `.hexide/`

`.hexide/` is a folder in each repository, read by both the architect and hexide-review before they look at code. It is data, not code, and the owner or the architect writes it. Files *(proposed names)*:

- **`.hexide/context.md`:** what the repository is, its layers and crates, who consumes it outside the repository (named repositories), and what deliberately exists for those consumers. Example for sc-runtime: "sc-runtime is a framework; its crates are used by consuming repositories, not only inside this repo."
- **`.hexide/exceptions.yaml`:** one entry per rule or exception:

  ```yaml
  - id: X1
    applies_to: crates/sc-runtime-sqlite
    rule: minimal (default 13)
    statement: Keep sc-runtime-sqlite; it is not dead code.
    reason: <the owner's reason, in his words>
    source: Rand, <date>
  ```

  An exception without `reason` and `source` is invalid. The reviewer quotes the id whenever it suppresses a finding.

How it fits with the defaults: a repo-level exception is the "departure, stated with its reason" that the README already allows (The defaults). It lives in one place per repository.

## 4. Open for Rand

1. **Names:** the schema id, `.sc/hexide/settings.yaml` with `reports_dir`, the default report folder, the `.hexide/` file names, and the render script name.
2. **hexide-bd's `hexide-reviewer`:** keep it as the wrapper that files beads, rename it, or retire it.
3. **Installation:** hexide-review and its templates live here. Do they reach other repos as an atm-bd installer plug-in (installer design pending your and skillrx's review), or some other way?
4. **sc-runtime-sqlite:** the reason it is kept, in your words, for the first `.hexide/exceptions.yaml` entry.
