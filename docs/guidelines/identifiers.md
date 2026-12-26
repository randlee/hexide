# Identifiers: ULID unless a UUID is required

Status: Proposed. Drafted 23 Dec 2026 from the owner's direction of that day. Not yet approved.

Hexide: hexagonal architecture (ports and adapters) with onion-style layering, plus four rules: flat layers, data over code, errors as values, one source of truth.

## The rule

An identifier is a ULID.

The question to ask of any identifier is: **will anyone ever care when this item was created?** Unless the answer is unquestionably no, it is a ULID. A doubtful case is a ULID.

A UUID is for compatibility: an external interface that requires one. If there is a choice, choose a ULID over a UUID.

## Why

A ULID carries the time it was created and sorts by it, so the question "when was this made, and what was made before it" is answered by the identifier itself, without a second field that can be missing or wrong. A UUID answers neither.

The two are the same size, 128 bits. A ULID can therefore be handed to an interface that wants a UUID with no loss, and the reverse costs the creation time for ever.

## At a compatibility boundary

- The value is a ULID everywhere inside the system.
- Where an external interface requires a UUID, the ULID is cast to one at that boundary and nowhere else: the same 16 bytes, shown in the other form.
- The adapter that makes the cast is the only code that names the UUID type, and it names the interface that requires it.

For example, an interface that must keep returning a GUID for older callers returns the ULID cast to a GUID. The identifier does not become a GUID.

## Forms

| Where | Form |
|---|---|
| In memory and in a binary layout | 16 bytes, most significant first |
| As text (JSON, logs, file names) | the 26 characters of the ULID |

A library has one identifier type. It does not depend on a ULID library and a UUID library side by side; a UUID library belongs only in the adapter that needs the cast.

## Applying the question

| Item | Will anyone ever care when it was created? | Identifier |
|---|---|---|
| A measurement, a result, a record, a job, a session | yes | ULID |
| A thrown exception for a real-time error | yes: when it happened is the first thing asked | ULID |
| A configuration or a setup someone built | yes | ULID |
| A value an external protocol defines as a UUID | not ours to decide | UUID, by cast at the adapter |

A UUID chosen because the answer is "no" states the reason beside it. "Nobody asked for the time yet" is not that reason.

## Thrown exceptions

Hexide avoids thrown exceptions: errors are values, and code never unwraps without a documented reason. Throwing stays the rare case.

Within that, throwing an exception that contains a ULID is a rarely used but important strategy: it stamps a time on a real-time error at the moment it occurs, wherever the exception is finally caught and logged.

- **The log takes its time from the ULID.** When such an exception is logged, the timestamp in the log is based on the exception's ULID, which stamps the time it was created, not on the time the logging call ran.
- **A more specific exception keeps the ULID of the one it came from.** When an exception is converted into a more specific exception, the derived one uses the ULID of the base and does not take a new one.

## What is not an identifier

- A content hash is not an identifier, even when it is 128 bits and stored in the same kind of field. It is derived from content, not created at a time, and this rule does not apply to it.
- A number a database assigns to a row is that database's key, not an identifier under this rule.

## In tests

A test takes its identifiers from a source it supplies and seeds, never from the clock, as the [deterministic tests](deterministic-tests.md) guideline requires of every effect. An identifier that embeds the time makes this matter more, not less.
