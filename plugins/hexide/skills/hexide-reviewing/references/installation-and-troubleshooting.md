---
name: installation-and-troubleshooting
version: 0.1.0
description: Installing and finding sc-compose and Python for the hexide-reviewing skill, minimum versions, PATH issues, validation and known issues.
---

# Installation and troubleshooting

## Install the plugin

```
/plugin marketplace add randlee/hexide
/plugin install hexide@hexide
```

sc-compose is still needed at run time to render the report.

## Check first

```bash
which sc-compose && sc-compose --version
which python3 && python3 --version
```

If both are found and meet the minimum versions, skip to Validation.

## Find an existing install

```bash
for p in "$HOME/.cargo/bin/sc-compose" "$HOME/.local/bin/sc-compose" "/opt/homebrew/bin/sc-compose" "/usr/local/bin/sc-compose"; do
  [ -x "$p" ] && echo "Found at: $p"
done
```

## Install

- **macOS:** `brew install randlee/tap/sc-compose`
- **Windows:** `winget install randlee.sc-compose`, or `scoop bucket add randlee https://github.com/randlee/scoop-bucket` then `scoop install sc-compose`
- **Any platform, from source:** `cargo install sc-compose`
- **Python 3.11 or later:** `brew install python`, `apt install python3`, or `winget install Python.Python.3.12`. PyYAML is needed only if `.sc/hexide/settings.yaml` exists: `python3 -m pip install pyyaml`.

## Minimum versions

- sc-compose 1.9.0, the version the templates and tests were checked with. It provides `@<path>` includes and `render --file --var-file --output`.
- Python 3.11 or later.

## PATH troubleshooting

Claude Code's bash inherits a minimal PATH that can miss `~/.cargo/bin` and Homebrew. Use the full path, or run `export PATH="$HOME/.cargo/bin:/opt/homebrew/bin:$PATH"` for the session.

## Validation

```bash
python3 -m unittest discover -s plugins/hexide/tests
```

This renders both agents from their templates, checks the committed agents against a fresh render, and renders the example review as a report. All five tests must pass.

## Known issues

- An agent template referenced from outside the plugin needs `--root` set to the plugin directory, because `@<…>` includes are confined to the root.
- An `.xhtml` panel served as `text/html` still renders, because the page is valid as both XHTML and HTML.
