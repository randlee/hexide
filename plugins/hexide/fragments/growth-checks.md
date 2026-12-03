---
metadata:
  name: growth-checks
  description: What a Hexide review hunts for in every crate, so the code that remains is small, hardened and reusable.
---
Hunt for excess in every crate in scope, whether or not it is over its budget:
- **Not needed.** Code, exports, dependencies or files with no requirement or owner decision behind them, and code nothing calls (dead code). An export used by a consuming repository is not dead.
- **Duplicated.** The same logic, wiring, error handling, decoder, constant or helper written twice, in this crate or across the workspace. The fix keeps one copy in the crate that owns it.
- **Provided already.** Hand-written code a linked dependency already does (argument binding, retries, waits, serialization, lock handling). Name the dependency's feature.
- **In the wrong crate.** Logic in a surface (a CLI or a binding), runtime wiring outside the composition root, logic or adapter decoding in a types crate, non-configuration code in a configuration crate.
- **Data written as code.** Tables (error ids, seed rows) that belong in data files or data-only constants.
- **Not reusable.** A design that only fits one caller where a small, general one would serve every caller in the workspace, or a module that can't be used without pulling in unrelated crates.
- **Not hardened.** Guards that hide a failure instead of returning it as an error value, unbounded waits, poll loops, panics on input.

For every finding, estimate `lines_saved` (production lines removed from the finding's crate) and, when code moves, `lines_added_elsewhere` with the destination crate. Count production lines as `sc-lint` does: non-blank, non-comment lines outside test code and data-only constants files. When the scope has budgets, report each crate's production lines, budget, and the total `lines_saved` if every finding is applied.
