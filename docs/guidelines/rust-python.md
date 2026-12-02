# The Rust-Python interface (PyO3 and wheels)

Status: Proposed. Drafted 1 Dec 2026 by arch-ai from the Python addendum outline of 28 Nov and the sc-agent rulings since. Not yet approved.

Hexide: hexagonal architecture (ports and adapters) with onion-style layering, plus four rules: flat layers, data over code, errors as values, one source of truth. In those terms a Python binding is a **driving adapter**. It is thin and holds no logic, and every operation it offers is reachable from the Rust library API.

The aim is to blur the line between Python and Rust. A Python tool is a first-class owner in the same architecture: it uses the same error values, types, logger, configuration and store as the Rust code, and has its own schema.

## Core rules

1. **Errors are values in Python too.** A result object mirrors `Result<T, E>`. An operational failure never raises; exceptions are only for API misuse (`TypeError`, `ValueError`).
2. **Strict pyright.** Stubs (`.pyi`) and `py.typed` ship in the wheel, and a typed example passes pyright in strict mode in CI.
3. **Rust types are the types.** Python sees the Rust-defined types. There are no parallel dataclasses or dict shapes kept up by hand.
4. **One logger, injected.** The wheel exposes the crate's own sc-observability logger. Python obtains it and passes it back into calls, so the process has one logger and one queue. Library code never forwards records to Python `logging`.
5. **Configuration goes through sc-config.** `.sc/` YAML, JSON and TOML are loaded by sc-config's wheel, with layering, environment overrides and provenance. No PyYAML.
6. **A Python tool manages its own schema, in Python, on the shared store** (default 16).
   - The tool owns its table definitions and its schema version in its own package; the shared wheel holds none of them.
   - The wheel lets the tool register an owner and version, run its own statements, and join to the core on the run id. It does so with the store's lock wait, cancellation and typed errors.
   - Reads and writes are separate objects, so a read-only client gets only the reader.
   - A small Rust crate per tool is only the fallback.

## The packaging pattern (rulings of 30 Nov to 1 Dec, sc-agent)

7. **One extension module per process.** Every Python API of a product is built into one wheel from one binding crate. That gives one copy of sc-observability and one logger. In sc-agent, the `sc-agent` wheel built from `sc-agent-py` registers the decidr, agent and sitr bindings as `sc_agent.decidr`, `.agent` and `.sitr`, with one shared logger and config.
8. **A product may also ship a standalone wheel** when consumers need it on its own. sitr ships as the `sitr` wheel and also inside `sc-agent`, and its README says so.
9. **One binding crate per wheel; the CLI and library crates carry no PyO3.** All of a wheel's PyO3 code lives in that wheel's binding crate. A CLI crate stays a CLI. Where a library type needs to be a Python class, the library may add `#[cfg_attr(feature = "python", pyo3::pyclass)]` behind an off-by-default `python` feature that only the binding crate enables, so its normal dependency tree shows no pyo3.
10. **A crate that only needs the LLM stack doesn't pull in the others.** For example, the `agent` CLI and the `sc-agent` crate depend only on the LLM stack; the combining wheel crate is the only one that depends on everything.

## Further rules (seen in these repositories)

11. **Panics never cross the boundary.** A Rust panic comes back as an error value of kind Internal, not as PyO3's `PanicException`.
12. **Error kinds are derived, not transcribed.** The Python kind list comes from one list Rust exports, and a parity test checks it.
13. **Effects stay explicit.** The Rust core doesn't read the process environment. The Python entry point snapshots `os.environ` at the call and passes it in, and tests pass their own. One documented exception: the keyring account comes from `USER` or `USERNAME` in that snapshot, and the install docs say that launchd, cron and `env -i` may leave both unset.
14. **Cancellation and the GIL.** Blocking calls release the GIL. `KeyboardInterrupt` is caught inside the call and turned into the injected cancellation, which returns a cancelled error value. No sleeps.
15. **Tests run against the built wheel** in a clean venv, with nothing the wheel replaces installed and no network ([deterministic tests](deterministic-tests.md)).
16. **The workspace build doesn't break.** The binding crate links under `cargo build --workspace` on every OS. The macOS extension-module link arguments were a defect on sc-agent, 28 Nov.
17. **Release:** a checksum-verified prerelease first, then PyPI. Workflows come from the sc-publish kit input, never from hand-edited outputs. Version floors come from the repository's floor policy.
18. **Names:** the PyPI and crates.io names are checked before they're proposed, and every name goes to the owner (cross-repo guideline, section 4).

## Removed after the owner's review (do not reintroduce)

- "The binding crate is not published to crates.io." That was one plan's choice, not a rule.
- "One database per repository." That is one application's layout. sc-runtime scaffolds two stores, and the pattern is a shared, extensible schema.
- "A Python tool reaches the database only through the Rust port." Wrong: the tool owns its tables and statements in Python.

## Open

- What the wheel exposes for owner and version registration, a tool's own statements, and the read side.
- Whether an `unwrap()` convenience that raises a single exception type is allowed on the result object.
- Whether stubs are generated from the Rust source, or hand-written and checked by a parity test.
