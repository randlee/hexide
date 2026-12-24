---
name: report
version: 0.1.0
description: The pages of the unsafe report, what each flag means, how the folders are named, and the formats of the data files the report reads.
---

# The unsafe report

## Folders

```
site/reports/unsafe/
  index.html, index.json                       every run, newest first
  <YYYYMMDDTHHMMSSZ>-v<version>-<sha8>/
    report.html                               the repository: a summary, then one panel per crate
    results.json                               everything the pages were rendered from
    abi/<library>/<interface version>/
      interface.html                          the whole C interface, the risks and mitigations
      <binary>-<version>-<sha8>.html          one binary: its identity, declared against exported
```

A repository can have several libraries, a library several interface versions, and an interface version several binaries. A binary is filed under the interface version it reports, so a binary of a newer version than the declarations follow gets its own `interface.html`, marked "version differs". `<version>` of a binary is its file version, or the version it reports when the file has no version resource; `<sha8>` is the first eight digits of its SHA-256.

## What is found

Sites come from ast-grep's parse of the source: `unsafe` blocks, `unsafe fn`, `unsafe impl`, `unsafe trait`, `extern` blocks and inline assembly, in every crate of the workspace. Code under a `tests` module or a `tests/` folder is marked as test code.

The C interface of a library is read from its interface modules: functions in `extern` blocks, and exports looked up by name (a field initialised by a call whose last argument is the export's name, with the field's function type, written out or as a type alias, as the signature; the name may be bytes with a closing zero; an `Option` field is an optional function).

## Flags

| Flag | Meaning |
|---|---|
| module not declared | The site is in production code and no entry of `modules.toml` covers its file |
| no SAFETY comment | A block, `unsafe fn`, `unsafe impl` or `unsafe trait` in production code has no `SAFETY` comment above it, above the statement that holds it, or earlier in the same function. An `unsafe fn` of a trait impl is exempt: its contract is the trait's |
| signature not found | An export is looked up by name and the type of its field is not a function type alias in the interface modules |
| not in the header | We declare a function the header does not |
| parameter count differs | Our declaration and the header disagree on the number of parameters |
| declared but not exported | A function we require is not exported by this binary |
| no header facts | The declarations were not compared with a header |
| not approved | `approved` is empty in the library's data file |
| open | A risk whose `status` is not `mitigated` |

A comment that is neither directly above its site nor above the statement that holds it is shown as a note with its distance, not as a flag. Types of parameters are shown side by side and are not compared.

## Warnings

A warning is unsafe code that should go, where a flag is a rule that is broken. The report makes two kinds, both shown in amber on the site, counted per crate and in the summary:

| Warning | From |
|---|---|
| a pattern's title, such as "zeroed value" or "libc call" | `patterns.toml` of the skill: an operation inside the site that usually has a safe form. The advice is the tooltip. A module accepts a pattern with a reason, and the site then shows "accepted" |
| to reduce, to remove | The `plan` of the site's module in `modules.toml`, with its `plan_note` |

## modules.toml

```toml
schema = "hexide-unsafe-modules/1"

[[module]]
path = "src/ffi"                 # a file or a folder, from the repository root
purpose = "interface"            # interface | memory-primitive | test-support
library = "sample"               # for an interface to an external C library: its id
reason = "The C interface of the sample library, behind functions that return Result."
plan = "reduce"                  # optional: keep (default) | reduce | remove
plan_note = "Replace the lookups by name with an extern block."   # required with reduce or remove

[[module.accept]]                # optional: a pattern of patterns.toml that stays, and why
pattern = "libc-call"
reason = "No safe wrapper ends the process with an exit code."
```

## libraries/<id>.toml

```toml
schema = "hexide-unsafe-library/1"
id = "sample"
title = "Sample device library"
spec = "The vendor's header sample.h, interface version 2.1"
spec_version = "2.1"             # the version the declarations follow
modules = ["src/ffi.rs"]         # where the interface is declared
prefixes = ["sample_"]           # optional: only functions whose names start so, when a module declares two libraries
wrapper = "Sample in src/ffi.rs" # the one place that calls the library
approved = "the owner, 2026-01-15"   # empty until a person has approved the file

[[risk]]
id = "R1"
area = "buffer convention"
risk = "sample_read writes up to the size it is given, with no check of its own"
mitigation = "The size passed is the length of the slice the buffer pointer comes from."
evidence = "Sample::read in src/ffi.rs"
status = "mitigated"             # mitigated | open | accepted
seen_in = "sample.dll 2.1.0.7: ..."  # optional; a binary named here shows the risk on its page
```

## Risk areas to consider for every library

Calling convention and preserved registers; buffer and size conventions; who owns and frees memory; threads the library starts and calls back on; errors and how they are read; loading, unloading and process exit; declarations against the header; behaviour that differs between versions.
