# Decision: Language bindings return errors as values

**Status:** Proposed  
**Version:** 0.1.0  
**Created:** 2026-12-21  
**Last Updated:** 2026-12-21  
**Owner:** Rand Lee  
**Decision Date:** 2026-12-21  

---

## ADR-HEX-0003: Language bindings return errors as values

**Status:** Proposed  

### Related Documents

**Architecture Decisions:**

- ADR-HEX-0001

### Context

A Python binding raised several exception classes. It used a table to choose a class for each error class, and it rewrote messages from the library's errors at several call sites. Some failures reached Python with no code at all. Each binding change added more of these translations, and error detail was lost at every step.

The Rust library already returns `Result<T, Error>`, with one error type per library surface. PyO3's default turns `Err` into a raised exception, so the binding had to choose an exception class and the translations followed. Pyright and mypy narrow a returned union, so a typed caller that uses an error result as a value gets a type error. Neither tool tracks exceptions.

**Problem Statement:**

Converting a library's error values into exceptions at the binding boundary adds logic to a driving adapter and loses error detail. It also takes away the type checker's enforcement of error handling.

### Decision

1. A language binding is a driving adapter (ADR-HEX-0001). It converts values and holds no error logic.
2. A fallible binding function returns the library's result as a value: `T | <Error>` in Python, where `<Error>` is the library's one error type exposed as a single class.
3. The error class carries the library error unchanged: its stable code, message, details, hints and cause chain. The binding does not reword, reclassify or rebuild it.
4. The binding raises no exception for a library failure. A panic is still a bug, but every driving adapter catches it at its boundary and returns it as the same error document, with the library's internal-error code. A CLI and a binding therefore give the same result for a panic. Only failures the library never observes, such as an interrupt from the user or the interpreter running out of memory, stay outside the error value.
5. When the binding receives an argument of the wrong type, it passes the value to the library's own conversion and returns that conversion's error value. It adds no binding-side check that duplicates a library check.
6. The type stubs declare each fallible function's return type as `T | <Error>`, so type checkers enforce the check.
7. A binding has no table that maps error classes to exception types.
8. The error is one data shape, with one serialised form owned by the error type. Every driving adapter emits that same document: a CLI's `--json` error, a binding's error value (its fields and its JSON form) and an HTTP error body are identical for the same failure. An adapter that replaces another, such as a CLI rewritten in Python, gives the same data. No adapter formats or reshapes the error, and no adapter drops any of its information: code, message, details, hints, locations and the whole cause chain reach every surface.
9. The error document has a versioned schema, published by the error library. Libraries and languages interoperate through that schema.

### Consequences

- Error detail is the same in every adapter and in the library. A CLI, a binding and an HTTP surface give the same error document for the same failure.
- A typed caller cannot use an error result as a value without a type-checker error.
- An untyped caller that ignores the check passes the error value along, and the failure shows up later. Bindings document this.
- Moving an existing binding from exceptions to returned errors breaks its callers, so it ships as a breaking release.

### Alternatives Considered

**One exception class carrying the library error.** This removes the class table, but the conversion still happens at the boundary and type checkers do not see the failure. Rejected.

**A per-class exception hierarchy.** It needs a mapping table in the adapter, which is logic in a driving adapter. Rejected.

**A result wrapper object with ok, value and error fields.** It adds a type that every caller must unwrap, while the plain union already narrows in pyright and mypy. Rejected.
