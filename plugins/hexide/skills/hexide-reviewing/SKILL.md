---
name: hexide-reviewing
version: 0.1.0
description: Review code or a plan against Hexide (ports and adapters, onion layers, flat layers, data over code, errors as values, one source of truth) and write an HTML report. Use when asked for a hexide review, an architecture review of crates or a PR, or "does this follow hexide".
---

# Reviewing against Hexide

The `hexide-reviewer` agent returns findings as fenced JSON, and this skill renders them as an XHTML report with sc-compose.

## Step 1: Verify sc-compose is installed

```bash
which sc-compose && sc-compose --version
```

If it isn't on PATH, check the usual install locations. Claude Code's bash may not share your shell's PATH:

```bash
for p in "$HOME/.cargo/bin/sc-compose" "$HOME/.local/bin/sc-compose" "/opt/homebrew/bin/sc-compose"; do
  [ -x "$p" ] && echo "Found at: $p" && break
done
```

If it isn't installed, read `references/installation-and-troubleshooting.md` before going on. Don't run the review without it.

## Agent Delegation

| Operation | Agent | Returns |
|---|---|---|
| Review a scope | `hexide-reviewer` | Fenced JSON with the findings, the exceptions applied, and what wasn't checked |

Use the Agent Runner to invoke `hexide-reviewer` (listed as `hexide:hexide-reviewer` when installed as a plugin), as defined in `${CLAUDE_PLUGIN_ROOT}/agents/registry.yaml`, with these parameters:
- `repo_root`: the repository checkout;
- `revision`: the commit to review (`git rev-parse HEAD` unless the user names another);
- `scope`: the crates, paths or plan file the user asked about;
- `consumers` (optional): checkouts of repositories that use this one.

## Usage

1. Run Step 1.
2. Invoke `hexide-reviewer`. If the JSON is unfenced or malformed, or `success` is false, report the error code and stop.
3. Save the JSON to a temporary file and render the report:
   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scripts/hexide_report.py" --review <review.json> --repo <repo_root>
   ```
   The report goes to `reports_dir` from `.sc/hexide/settings.yaml`; `references/report.md` explains naming, sources and the index.
4. Tell the user:
   - the report's path;
   - the count of findings by kind;
   - every exception applied, by id;
   - what wasn't checked.

   Don't paste the findings; they're in the report.

Repository context and exceptions live in `.sc/hexide/` (`context.md`, `exception.yaml`). The agent reads them, and every finding it suppresses cites an exception id.
