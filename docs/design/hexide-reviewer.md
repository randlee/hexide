# Design: hexide-reviewer, its HTML report, and repo context in `.sc/hexide/`

Status: design for the owner's approval, 1 Dec 2026. Names marked *(proposed)* are the owner's to decide. Implemented in this PR: `plugins/hexide/` (fragments, the two agent templates and their registry, the `hexide-reviewing` skill with its sc-compose report templates, render script, example and tests).


## 1. The hexide-reviewer agent

It is read-only and lives in this repository, because it uses neither ATM nor beads. It reviews one scope, which can be crates, paths, a PR or a plan, at one revision.

**Reads, in this order:**
1. the repo's `.sc/hexide/` (section 3);
2. this repository's README defaults and the guidelines that apply;
3. the code at the given revision.

**Returns** exactly one fenced `json` block, with nothing outside it. Schema *(proposed name `hexide-review/1`)*:

```json
{
  "schema": "hexide-review/1",
  "repo": "randlee/sc-runtime",
  "revision": "<commit sha>",
  "scope": ["crates/sc-cron"],
  "context_read": [".sc/hexide/context.md", ".sc/hexide/exception.yaml"],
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
- A finding that proposes deleting something needs evidence that nothing uses it, checked across the consuming repositories named in `.sc/hexide/context.md`, not only this repository. Unused inside a library or framework repo doesn't mean dead. This is the sc-runtime-sqlite mistake.
- A `simplification` finding is the first check from the architect role: code that needn't exist, guards against what a dependency already prevents, or a limit met by moving code elsewhere.
- No finding without a file, a line and quoted evidence. Every exception it applies is listed, so a suppression is never silent.

**Relation to hexide-bd:** see section 4. `hexide-bd-review` runs this review, then files the findings as bd issues.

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
  - Agent text is labelled "written by the hexide-reviewer agent".
  - Each panel has a "Copy JSON" and a "Copy Context" button.
  - The page ends with the reply line "Reply e.g.: accept F1-F4, reject F5, change F6 to: <text>".
- **Test:** render a fixed review JSON, check it is well-formed, and check every finding has a panel. No model call is needed.

## 3. Repo context in `.sc/hexide/`

Everything for Hexide in a repository lives in one folder, `.sc/hexide/`: the report settings (section 2) and the repo context. There is no separate `.hexide/` folder. It is read by both the architect and hexide-reviewer before they look at code. It is data, not code, and the owner or the architect writes it. Files *(proposed names)*:

- **`.sc/hexide/context.md`:** what the repository is, its layers and crates, who consumes it outside the repository (named repositories), and what deliberately exists for those consumers. Example for sc-runtime: "sc-runtime is a framework; its crates are used by consuming repositories, not only inside this repo."
- **`.sc/hexide/exception.yaml`:** one entry per rule or exception:

  ```yaml
  - id: X1
    applies_to: crates/sc-runtime-db-sqlite
    rule: minimal (default 13)
    statement: Do not remove crates/sc-runtime-db-sqlite, even though nothing in this repository references it.
    reason: It will be used by template consumers and integrated into sc-runtime more thoroughly in the future.
    source: owner decision, 2026-12-01
  ```

  An exception without `reason` and `source` is invalid. The reviewer quotes the id whenever it suppresses a finding.

How it fits with the defaults: a repo-level exception is the "departure, stated with its reason" that the README already allows (The defaults). It lives in one place per repository.

## 4. Agents in hexide-bd: composed from one source, not copied


| Agent | Lives in | Role |
|---|---|---|
| `hexide-design-architect` | hexide | The standing architect across leads and repos ([template](../../plugins/hexide/agents/hexide-design-architect.md.j2)) |
| `hexide-reviewer` | hexide | Read-only review that returns fenced JSON, plus the HTML report (sections 1 and 2) |
| `hexide-bd-architect` | hexide-bd | Previously hexide-bd's `hexide-architect`. It owns one wave: plans it, rules on requests, makes the final commit, pours the next wave. It shares the architecture text with `hexide-design-architect`. |
| `hexide-bd-reviewer` | hexide-bd | Previously hexide-bd's `hexide-reviewer`. It is `hexide-reviewer`, plus filing each finding as a bd issue in a specified beads folder. |

**No copying.**
- Text the agents share lives once, as fragments in this repository *(proposed folder `templates/fragments/`)*:
  - the Hexide definition line and the defaults summary;
  - the first check ("does this need to exist?");
  - the `.sc/hexide/` reading rule;
  - the review rules and the JSON schema;
  - the report rules.
- Each agent file is an sc-compose `.j2` template that includes the fragments it needs and adds only its own role text. This covers hexide's own two agents too: they're rendered from the same fragments, so hexide's agents and hexide-bd's can't drift apart.
- The rendered agents under `plugins/hexide/agents/` are committed build output of the templates, regenerated by `scripts/render-hexide-agents.py` at the marketplace version; a test and CI fail if they differ from a fresh render.
- hexide-bd's templates (`hexide-wave-arch.md.j2`, `hexide-bd-review.md.j2`) include hexide's fragments at a pinned hexide version. They're never pasted in.
- **Everything is pulled when the wheel is built, never at install.**
  - The wheel build pulls, from each source at a pinned revision, the fragments, templates, guidelines and agents of hexide, and the skills, templates and agents of hexide-bd.
  - Installing the wheel needs no access to either repository and no network.
  - The wheel records each document's source repository and revision, and each installed file is tracked with sc-sha.
  - Test: install from the built wheel with no network, and check every agent renders.
- `hexide-bd-review` adds only:
  - the bd folder parameter;
  - one issue per finding, with its id, file:line, evidence and fix;
  - a summary issue linking the report.

  A null result files nothing.
- The test: render each agent from its template, then check that every shared fragment appears exactly once and unchanged.
- Not yet checked: which sc-compose include mechanism to use across two repositories. That gets confirmed before the build.

## 5. Open for the owner

1. **Names:** the schema id, `.sc/hexide/settings.yaml` with `reports_dir`, the default report folder, the `.sc/hexide/` file names, the render script, and the fragments folder.
2. **Installation:** hexide-reviewer, its templates and the fragments live here. Do they reach other repos as an atm-bd installer plug-in (installer design pending review), or some other way? Answered for Claude Code only: the repository is a plugin marketplace (`/plugin install hexide@hexide`). Reaching other repos through the atm-bd installer is still open.
