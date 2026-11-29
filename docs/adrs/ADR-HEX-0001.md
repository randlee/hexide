# Decision: The Hexide pattern and its vocabulary

**Status:** Proposed  
**Version:** 0.1.0  
**Created:** 2026-11-28  
**Last Updated:** 2026-11-28  
**Owner:** Rand Lee  
**Decision Date:** 2026-11-28  

---

## ADR-HEX-0001: The Hexide pattern and its vocabulary

**Status:** Proposed  

### Related Documents

**Architecture Decisions:**

- ADR-HEX-0002

### Context

Several projects are built to the same shape: a library core, thin command-line and language-binding surfaces, and replaceable storage, transport and logging. The shape was described differently in each project, in home-made words, and reviewers and agents applied it unevenly.

**Problem Statement:**

A project needs one named pattern, stated in standard architecture terms, that designers and reviewers apply the same way.

### Decision

A project that adopts Hexide is structured as hexagonal architecture (ports and adapters) with onion-style layering.

1. The core defines ports. A port is a public trait, or plain types, through which a capability is consumed.
2. A driven adapter implements one port for one technology.
3. A driving adapter is a thin surface that calls the library API and holds no logic.
4. The composition root is the entry point. It constructs the adapters and injects them into the core.
5. Only the composition root names a concrete adapter.
6. Dependencies point inward and down. The core does not depend on an adapter.
7. Four rules are added to that pattern: flat layers (ADR-HEX-0002), data over code, errors as values, and one source of truth.
8. Designs, reviews and agent prompts use the terms port, driven adapter, driving adapter, composition root, dependency rule and dependency inversion with the meanings above.
9. A prompt or review that names Hexide states this definition first: "Hexide is hexagonal architecture (ports and adapters) with onion-style layering, plus four rules: flat layers, data over code, errors as values, one source of truth."

**Key Principles:**

- Capabilities are consumed through ports and supplied by injected adapters.
- The standard terms carry the reasoning; the name Hexide is a label for the whole.

### Rationale

Hexagonal architecture and onion layering are widely documented, so people and language models already reason well in their terms. A coined name alone carries no prior knowledge, which is why the definition is stated wherever the name is used. Naming the whole lets a finding or a plan cite one thing.

### Consequences

**Positive:**

- A storage, transport or logging technology is replaced by writing one adapter.
- Tests run the core against scripted adapters, with no network and no timing.
- Reviews in different projects cite the same terms.

**Negative:**

- A capability that one module used directly now needs a port and an injection point.
- The composition root grows as adapters are added.

### Alternatives Considered

#### Alternative 1: Plain hexagonal architecture

**Description:**

Adopt ports and adapters with no additions.

**Pros:**

- Nothing project-specific to learn.

**Cons:**

- It says nothing about dependencies between adapters, about variation as data, about error handling or about duplicated facts.

**Why Rejected:**

The four added rules are where designs in these projects went wrong when left unstated.

#### Alternative 2: A layered architecture with no ports

**Description:**

Name layers and let each layer call concrete crates below it.

**Pros:**

- Fewer traits.

**Cons:**

- Replacing a technology edits its callers, and tests need the real technology.

**Why Rejected:**

Replaceable adapters and tests without real effects are requirements of these projects.

### Implementation

A project adopts this record by reference to its id and version, or copies it as its own record marked as derived from it.
