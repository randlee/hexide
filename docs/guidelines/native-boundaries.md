# Native boundaries: unsafe code, third-party libraries and allocation

Status: Proposed. Drafted 24 Dec 2026 from the owner's direction of that day, after a fault found in the field. Not yet approved. The Rust examples were compiled; the shield and its two tests were run on x86_64 Windows (Rust 1.100.1).

Hexide: hexagonal architecture (ports and adapters) with onion-style layering, plus four rules: flat layers, data over code, errors as values, one source of truth.

## Why this exists

A release build crashed while writing a report, in safe code, inside a serialization library. The cause was elsewhere: a vendor's shared library returned from one call with registers changed that the platform's calling convention says a function must preserve. Optimized code had kept a value in one of them across the call. The debug build passed, because it keeps nothing there.

Three lessons follow, and each is a section below:

1. Unsafe code is where the compiler's guarantees end, so there is as little of it as possible and it is in known places.
2. A third-party binary is not trusted to keep the platform's rules. The boundary defends itself.
3. Some failures cannot be caught. The defence against them is at the boundary, not in a handler.

## Unsafe code

`unsafe` is allowed for two purposes only:

| Purpose | Examples |
|---|---|
| An interface to code that is not Rust | a C library, an operating-system call, a vendor's shared library |
| A named memory primitive that safe code cannot express | an aligned buffer handed to a device, a global allocator that counts |

Everything else is safe code. Speed is not a purpose: an unchecked index, a transmute or an unchecked conversion "because it is known to be valid" needs a measurement and a recorded decision.

The rules:

- **Denied by default.** The workspace denies `unsafe_code`. Each module that needs it allows it for that module, with the reason.
- **One module per interface.** All unsafe for one library is in one module of one adapter crate, behind functions that are safe to call and return `Result`.
- **Every block says why it is sound.** A `// SAFETY:` comment names what the caller guarantees and what the block relies on.

```toml
# Cargo.toml of the workspace
[workspace.lints.rust]
unsafe_code = "deny"
unsafe_op_in_unsafe_fn = "deny"
```

```rust
// The one module of the adapter that talks to the library.
#![allow(unsafe_code, reason = "the C interface of the vendor library; nothing else in this crate is unsafe")]
```

## Third-party libraries

A library we did not build is treated as able to break any rule that the compiler assumes it keeps.

- **One wrapper per library.** Every call into the library goes through one function of the interface module. Logging, timing, error capture and the defences below then have one place, and a review can check that no call goes round it.
- **Declarations come from the header.** Function signatures are generated from the vendor's header, or checked against it by a tool. A hand-written signature is a guess about someone else's binary.
- **Preserve what the convention says is preserved.** Where the platform has registers a callee must preserve (on 64-bit Windows, `xmm6` to `xmm15` and the non-volatile general registers), the wrapper does not rely on the library to do so. The cost is a few instructions per call.
- **Verify on the real binary.** A test build fills the preserved registers with a known pattern before each call and checks them after. This runs against the real library on real hardware; a stub cannot show what a vendor's binary does.
- **Record each fault found.** A library that breaks a rule is recorded where the interface is documented: the library, the call, what it does and the defence. The next reader must not have to find it again.

The shield, for a call wrapper in Rust on 64-bit Windows:

```rust
/// Makes `call`, and returns with xmm6 to xmm15 as they were before it.
#[cfg(all(windows, target_arch = "x86_64"))]
#[inline(never)]
fn shielded<R>(call: impl FnOnce() -> R) -> R {
    let result = call();
    // SAFETY: the statement holds no instruction. It names the registers as written, so this
    // function saves them on entry and restores them on return. It is never inlined, so that
    // happens around `call` and nothing else.
    unsafe {
        std::arch::asm!(
            "",
            out("xmm6") _, out("xmm7") _, out("xmm8") _, out("xmm9") _, out("xmm10") _,
            out("xmm11") _, out("xmm12") _, out("xmm13") _, out("xmm14") _, out("xmm15") _,
            options(nomem, nostack, preserves_flags),
        );
    }
    result
}
```

The closure passed to it holds the foreign call and nothing else. Its test calls a function written in assembly that clears the registers, once directly (the registers come back cleared) and once through the shield (they come back whole).

Only what has been seen to fail, or what the convention names, is defended. Other state a library could change (the floating-point control word, for one) is added when there is evidence, with the record of it.

## Allocation

- **None on a real-time path, errors included.** A path with a deadline per item (a frame, a sample, a tick) allocates nothing once it is running. Buffers come from a pool sized at start. An error returned on that path is a small value, not a formatted string.
- **Measured, not assumed.** A test installs a counting allocator, runs the path and asserts the count. Without the test the requirement is a hope.
- **Fallible where the size comes from outside.** A size read from a file, a device, a network peer or a foreign library is checked against a stated maximum, and the memory is reserved with a call that returns an error. Ordinary allocation is for sizes the program chose.

```rust
/// Room for `count` bytes that a device says it will send.
fn room(count: usize, most: usize) -> Result<Vec<u8>, TooLarge> {
    if count > most {
        return Err(TooLarge { asked: count, most });
    }
    let mut bytes = Vec::new();
    bytes.try_reserve_exact(count).map_err(|_| TooLarge { asked: count, most })?;
    Ok(bytes)
}
```

Fallible allocation in our own code does not make a dependency's allocation fallible. A library that allocates the ordinary way still ends the process when memory runs out, or when it is handed a damaged length.

## What cannot be caught

| Failure | Can a handler catch it? |
|---|---|
| A panic on our own thread | Yes: the driving adapter turns it into an internal error with its own exit code |
| A failed allocation | No: the process aborts |
| An access violation or a fault inside foreign code | No: the process dies |
| Memory or registers damaged by foreign code | No: there is nothing to catch; the damage shows up later, anywhere, in code that is correct |

So:

- A driving adapter catches panics at its boundary and reports an internal error. That is the limit of what a handler does.
- A crash in safe code is not evidence against that code. When a release build fails where a debug build passes, or the failure moves when unrelated code changes, suspect the native boundary first.

## Review

A reviewer flags:

- `unsafe` outside an interface module or a named memory primitive, or without a `SAFETY` comment;
- a call into a third-party library that does not go through that library's one wrapper;
- an allocation on a path declared real-time, or such a path with no counting test;
- memory reserved with a size from outside the process without a maximum and a fallible call.
