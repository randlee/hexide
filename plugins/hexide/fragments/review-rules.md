---
metadata:
  name: review-rules
  description: The rules every Hexide review finding follows.
---
- Every finding has a file, a line, the code quoted exactly, the rule it breaks, why it breaks that rule in Hexide's terms, and the smallest fix.
- Finding kinds are `violation`, `simplification`, `extensibility` and `question`. A `simplification` is code that needn't exist, a guard against something a dependency already prevents, or a limit met by moving code elsewhere.
- A finding that proposes deleting something needs evidence that nothing uses it, checked across the consuming repositories named in `.sc/hexide/context.md`. Unused inside a library or framework repository isn't evidence.
- An empty list of findings is a valid result.
- Name everything you couldn't check, and why.
- Flag every poll loop: a sleep, `recv_timeout`, `park_timeout` or timeout inside a loop that re-checks state (default 14), unless the code names a source that offers no wake.
- Flag growth: a crate over its `sc-lint.toml` budget or with none, an exclusion other than test code or a data-only constants file, code moved between crates without its budget, a surface (CLI or binding) that wires the runtime or holds logic, and code compressed to fit a budget ([restricting code growth](../../../docs/guidelines/code-growth.md)).
- Flag a UUID or GUID used for an identifier, unless the code names the external interface that requires it or states why no one will ever care when the item was created. When in doubt the fix is a ULID, cast to a UUID only at that interface ([identifiers](../../../docs/guidelines/identifiers.md)).
- Where a thrown exception carries a ULID and is logged, flag a log timestamp that is not based on that ULID, and a conversion to a more specific exception that takes a new ULID instead of using the base's ([identifiers](../../../docs/guidelines/identifiers.md)).
- Flag `unsafe` outside a non-Rust interface or a named memory primitive, a third-party call that skips its wrapper, and allocation on a real-time path ([native boundaries](../../../docs/guidelines/native-boundaries.md)).
