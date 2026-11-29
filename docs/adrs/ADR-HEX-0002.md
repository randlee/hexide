# Decision: Named layers, the dependency rule and flat layers

**Status:** Proposed  
**Version:** 0.1.0  
**Created:** 2026-11-28  
**Last Updated:** 2026-11-28  
**Owner:** Rand Lee  
**Decision Date:** 2026-11-28  

---

## ADR-HEX-0002: Named layers, the dependency rule and flat layers

**Status:** Proposed  

### Related Documents

**Architecture Decisions:**

- ADR-HEX-0001

### Context

A workspace of many crates was planned with a dependency table in which crates of one layer depended on each other: a logging crate depended on a configuration crate and on a storage crate in the same layer. The table had been approved, so reviewers accepted those edges. The sprint graph, one sprint per crate, then came out as a chain, and work that could have run side by side was planned in series. One of the edges had no symbol behind it at all, and another existed only for a later change.

**Problem Statement:**

Dependencies between crates of the same layer couple crates that should be replaceable and serialize work that should be parallel, and an approved table hides them.

### Decision

1. A project names its layers and places each crate in exactly one layer.
2. A crate depends only on crates in lower layers.
3. A crate does not depend on another crate in its own layer.
4. When a crate needs a capability that a crate in its own layer provides, the capability is a port in a lower layer. The providing crate implements the port. The composition root injects it.
5. Each edge in a project's dependency table names a symbol the depending crate uses today.
6. An edge with no such symbol is removed from the table and from the build manifest.
7. A tool checks the dependency table on every change. Prose does not enforce it.
8. Behaviour shared by crates of one layer moves to a lower layer. A difference between them stays in the higher layer.
9. A plan reports the width and the critical path of its sprint graph. A width of one across a layer of several crates is reported as a finding.

**Key Principles:**

- A layer is flat: its crates are peers with no edges among them.
- An edge exists because code uses it now, not because code may use it later.

### Rationale

Flat layers make every crate of a layer replaceable without touching its peers, which is the purpose of ports and adapters. They also make the sprint graph wide: crates of one layer can be built at the same time. Requiring a symbol per edge keeps anticipated dependencies out of the build, where they cost compile time and block parallel work for no present benefit. A mechanical check is needed because an approved table was read as permission and nobody re-examined its edges.

### Consequences

**Positive:**

- Crates of one layer are developed and reviewed in parallel.
- A peer crate is replaced or removed without changes to its siblings.
- The dependency graph can be read from the sprint graph, and a chain in it is visible at a glance.

**Negative:**

- A contract between two peers needs a port and its types in a lower layer, which can add a layer of contracts.
- The composition root carries the wiring that sibling dependencies used to hide.

### Alternatives Considered

#### Alternative 1: Allow listed sibling edges

**Description:**

Permit dependencies inside a layer when each one is listed in the dependency table and checked by a tool.

**Pros:**

- No extra ports; the table stays short.

**Cons:**

- The layer stops being a set of peers, sprints serialize along the listed edges, and each listed edge is accepted because it is listed.

**Why Rejected:**

This was the state that produced the serial plan and the unused edges.

#### Alternative 2: One crate per layer

**Description:**

Merge the crates of a layer so there are no siblings.

**Pros:**

- No sibling edges are possible.

**Cons:**

- Every consumer links every technology in the layer, and the crate cannot be built by more than one sprint at a time.

**Why Rejected:**

Each crate links only what it uses, and parallel work is a goal.

### Implementation

A project states its layer table and its dependency table in its own record and references this record by id and version. Its boundary check fails the build on an edge that is not in the table and on an edge between crates of one layer.
