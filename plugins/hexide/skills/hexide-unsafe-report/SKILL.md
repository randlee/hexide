---
name: hexide-unsafe-report
version: 0.1.0
description: Report every use of unsafe in a Rust repository per crate with its justification, and one page per external C library and interface version showing the whole C interface, the exact binaries, the risks and the mitigations. Use when asked for an unsafe report, an unsafe or FFI audit, "where is our unsafe code", or a C-ABI report of a vendor library.
---

# Unsafe report

Scripts find the unsafe code and the C interfaces, compare them with the vendor's header and binaries, and render XHTML panels with sc-compose and combine them into HTML pages. Nothing in the report is written by a model: what the code and the data files do not say is shown as missing. The rules it checks are in the [native boundaries guideline](../../../../docs/guidelines/native-boundaries.md).

## Step 1: Verify the tools

```bash
which sc-compose ast-grep cargo git && sc-compose --version && ast-grep --version
```

If one is missing, read `references/installation-and-troubleshooting.md` before going on. `clang` is needed only to read a header.

## Usage

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/hexide-unsafe-report/scripts/unsafe_report.py" --repo <repo root>
```

It prints one JSON envelope `{success, data, error}` and writes `site/reports/unsafe/<run>/`. Give the user the path of `report.html` and the counts of sites and flags. Exit 2 means nothing was written: report `error.code` and `error.message`.

## What the repository provides

All under `.sc/hexide/unsafe/` of the reported repository (formats in `references/report.md`):

| File | Written by | Holds |
|---|---|---|
| `modules.toml` | a person | Each module that may hold unsafe: its purpose and the reason |
| `libraries/<id>.toml` | a person | One external C library: interface version, interface modules, the one wrapper, risks and mitigations, who approved it |
| `binaries/<id>/<interface version>/*.json` | `abi_binary.py` | One binary: name, exact version, SHA-256, exports |
| `headers/<id>/<interface version>.json` | `abi_header.py` | The functions the vendor's header declares |

A repository with none of these still gets a report: every site is then flagged "module not declared".

## Collecting facts of a binary and a header

Run these on the machine that has the vendor's files. They write facts only: no path, and the file is never copied.

```bash
python3 scripts/abi_binary.py --binary <file> --library <id> --spec-version <v> --out-dir <repo>/.sc/hexide/unsafe/binaries/<id>/<v>
python3 scripts/abi_header.py --header <file> --library <id> --spec-version <v> --out <repo>/.sc/hexide/unsafe/headers/<id>/<v>.json
```

`abi_binary.py` needs only Python, so it can be sent to another machine over SSH and run there. For a file without a version resource, pass `--reported-version` and `--reported-by` with the version the library reports about itself.

## Rules

- Never write a justification, a risk or a mitigation into a data file to clear a flag. Draft one only when the user asks, from the comments in the code, mark the file as a draft and leave `approved` empty.
- Never copy a vendor's header or binary into a repository.
- A report of a private repository stays in that repository.

## References

- `references/report.md`: the pages, the flags, the folder names and the data file formats.
- `references/installation-and-troubleshooting.md`: tools, versions, errors.
- `examples/sample/`: a small repository with one library, used by the tests.
