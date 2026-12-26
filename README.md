# Hexide

**Hexide is hexagonal architecture (ports and adapters) with onion-style layering, plus four rules: flat layers, data over code, errors as values, one source of truth.**

This repository holds the architecture's shared decision records (ADRs) and its guideline. A project adopts Hexide by opting in to these records, or by adapting them as its own.

Status: draft. The records here are Proposed until their owner approves them.

## The pattern

- The core defines **ports**: public traits and plain types through which a capability is consumed.
- **Driven adapters** implement ports for one technology each: a store, a transport, a keychain, a clock.
- **Driving adapters** are thin surfaces that call the library: a CLI, a language binding, a server. They hold no logic.
- A **composition root**, the entry point, constructs the adapters and injects them. It is the only place that names a concrete adapter.
- The **dependency rule** holds: dependencies point inward and down. The core never names an adapter.

That much is standard hexagonal architecture with onion layering. Hexide adds four rules.

| Rule | Meaning |
|---|---|
| Flat layers | Crates in the same layer do not depend on each other. A capability one sibling needs from another is a port in the layer below, implemented by one sibling and injected into the other. |
| Data over code | Things that vary (providers, models, formats, limits, policies) are values. Adding one is configuration or one new adapter, never an edit to existing code. |
| Errors as values | Every fallible operation returns a result value. The kind of failure is a typed classification, separate from any retry loop. Panics are for bugs. |
| One source of truth | Each fact lives in one place: a constant, a table definition, a default, a rule. |

## Vocabulary

| Term | Meaning |
|---|---|
| Port | A public trait, or plain types, in a lower layer that a capability is consumed through |
| Driven adapter | A crate that implements a port for one technology |
| Driving adapter | A thin surface that calls the library |
| Composition root | The entry point that builds adapters and injects them |
| Dependency rule | Dependencies point inward and down, never toward an adapter |
| Dependency inversion | A sibling needs a capability: the port goes below both, one implements it, it is injected into the other |
| Flat layer | Crates in one layer have no edges among themselves |

The name Hexide never stands alone in a prompt or a review. State the definition line first and reason in the standard terms above.

## The defaults

A design starts from these. A departure is allowed and is stated with its reason.

1. One source of truth for every fact.
2. Errors are values; one error type per library surface, with stable ids.
3. Ports are public traits; adapters are private implementations.
4. Dependency rule: named layers, each crate in one, depending only on lower layers; checked by a tool.
5. Flat layers: no dependency between crates of one layer.
6. Data over code.
7. Effects go through ports and are injected: network, clock, sleep, keychain, filesystem, randomness, logger, storage.
8. Configuration is typed, resolved once at the composition root and passed in as values.
9. Driving adapters are thin.
10. Small public surface; related parameters travel in one struct; ids and validated values are newtypes.
11. Each crate links only what it uses.
12. Start from a reference implementation, in-house first.
13. Minimal: no code without a requirement that needs it.
14. One concurrency and cancellation model. A blocking wait wakes on the events that end it (data, cancellation, a deadline), never on a timer that re-checks state: no sleep, `recv_timeout` or `park_timeout` loop around a flag. Polling is allowed only where the source offers no wake (an external process or a file with no notification), and the code says which source and why. *(Amended, proposed 1 Dec 2026.)*
15. Secrets are never logged and are bound to the destination they were configured for.
16. Extensible schema over shared stores: writes and reads are separate ports; each owner's tables carry their own schema version; a store may be shared and extended by several owners.
17. Abstraction is earned. *(Proposed, 30 Nov 2026.)* A trait or wrapper is introduced when two or more implementations exist and the callers benefit; an effect's production adapter and its test double count as the two implementations, the reading consistent with default 7. A library is not wrapped in an abstraction of our own: where an imported crate already provides the abstraction, use it. A case that is not clear is a recorded decision.
18. Private by default, boundary where it matters. *(Proposed, 30 Nov 2026.)* Everything is internal unless a named consumer outside needs it. Visibility and the boundary check are two different tools: a private item cannot be used; a boundary rule says a visible item must not be used by the modules it names. Each module states its allowed dependents, and the boundary check is mandatory wherever an item has to be public for one consumer and must stay closed to the rest.
19. No flaky tests. *(Proposed, 30 Nov 2026.)* A test's result depends only on the code and the inputs the test declares: no real time, sleeps, polling state under a short timeout, network, ambient environment, shared paths, unbounded waits or scheduling order. Every wait has a hang guard as its deadline: one value per repository, far above any expected duration, that only ends a hung test and is never a pass/fail decision on a slow host; it is the one real-time bound a test may hold. Under a paused clock it is virtual, so a paused clock is for core tests only: a test that awaits real I/O runs on the real clock. A driven adapter's own tests use the real technology and synchronise on a handshake it emits; core tests never do. Patterns for sync, async and Python code: [deterministic tests](docs/guidelines/deterministic-tests.md).

## Checks on every plan

- Read the sprint graph as the crate graph. A chain or a diamond among sprints of one layer is sibling coupling until shown otherwise.
- For each edge in a dependency table, name the symbol that needs it. No symbol, no edge.
- For each sibling edge, name the port in the layer below, the adapter, and where the composition root injects it.
- An approved record does not settle a default: report the departure and the smaller design; the owner decides.
- Report the graph's width and critical path. A width of one on a multi-crate layer is a finding.

## Adopting Hexide

- **Opt in.** A project references a Hexide record by id and version. Its own layering record then states only its layer table and its departures.
- **Adapt.** A project copies a record and amends it as its own, marked as derived from the Hexide record and version.

## Records

| Id | Title | Status |
|---|---|---|
| [ADR-HEX-0001](docs/adrs/ADR-HEX-0001.md) | The Hexide pattern and its vocabulary | Proposed |
| [ADR-HEX-0002](docs/adrs/ADR-HEX-0002.md) | Named layers, the dependency rule and flat layers | Proposed |

Guidelines (Proposed): [deterministic tests](docs/guidelines/deterministic-tests.md), [cross-repo responsibilities](docs/guidelines/cross-repo.md), [the Rust-Python interface](docs/guidelines/rust-python.md), [Rust and Monty](docs/guidelines/rust-monty.md), [restricting code growth](docs/guidelines/code-growth.md), [identifiers](docs/guidelines/identifiers.md), [native boundaries: unsafe code, third-party libraries and allocation](docs/guidelines/native-boundaries.md).

Plugin (Proposed): [`plugins/hexide/`](plugins/hexide/) holds the agents `hexide-design-architect` (standing architect across leads and repositories) and `hexide-reviewer` (read-only review returning fenced JSON), composed with sc-compose from shared fragments, the `hexide-reviewing` skill that renders a review as an XHTML report, and the `hexide-unsafe-report` skill that reports the unsafe code of a Rust repository per crate and each external C library's interface, binaries, risks and mitigations as HTML. Design: [hexide-reviewer](docs/design/hexide-reviewer.md). Install in Claude Code: `/plugin marketplace add randlee/hexide`, then `/plugin install hexide@hexide`.

Planned: ports, adapters, the composition root and injected effects; errors as values; data over code and configuration; one source of truth; extensible schema over shared stores.
