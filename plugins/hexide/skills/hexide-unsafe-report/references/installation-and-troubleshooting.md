---
name: installation-and-troubleshooting
version: 0.1.0
description: Installing and finding the tools of the hexide-unsafe-report skill (sc-compose, ast-grep, cargo, git, clang, Python), minimum versions, and what each error code means.
---

# Installation and troubleshooting

## Check first

```bash
which sc-compose ast-grep cargo git python3
sc-compose --version; ast-grep --version; python3 --version
```

| Tool | Needed for | Minimum | Install |
|---|---|---|---|
| python3 | every script | 3.11 (`tomllib`) | python.org, or the system's package manager |
| sc-compose | rendering | 1.9 | `cargo install sc-compose` |
| ast-grep | finding the sites | 0.30 | `cargo install ast-grep --locked`, or `brew install ast-grep` |
| cargo, git | crates, revision | any current | rustup.rs, git-scm.com |
| clang | `abi_header.py` only | any current | Xcode command line tools, LLVM, or the system's package manager |

Claude Code's bash may not share your shell's PATH. Look in `$HOME/.cargo/bin`, `/opt/homebrew/bin` and `/usr/local/bin`, and add the folder to PATH for the session.

`abi_binary.py` needs Python 3.8 and nothing else.

## Errors

| Code | Cause | Fix |
|---|---|---|
| DEPENDENCY.MISSING, DEPENDENCY.SC_COMPOSE | A tool is not on PATH | Install it, or add its folder to PATH |
| TOOL.FAILED | cargo, git or ast-grep failed; the message holds its output | The repository must be a git checkout with a Cargo workspace that `cargo metadata` can read |
| DATA.INVALID | A data or facts file has the wrong schema, a missing key or an unknown purpose | Correct the file named in the message; formats are in `report.md` |
| BINARY.UNSUPPORTED | The file is not PE | Only Windows PE files are read today |
| HEADER.NOT_PARSED | clang could not parse the header | Pass include folders and defines with `--clang-arg` |
| RENDER.FAILED, RENDER.NOT_WELL_FORMED | sc-compose failed, or a page is not well-formed XML | Report it as a fault of the skill, with the message |
| REPORT.EXISTS | A run folder of the same second, version and revision exists | Run again |

## Validation

```bash
python3 plugins/hexide/tests/test_unsafe_report.py
```
