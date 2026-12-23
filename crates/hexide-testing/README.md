# hexide-testing

Test tools for patterns the Hexide architecture documents (the hexide
repository's `docs/`). It holds only what a Hexide document endorses; the first
is the deterministic-tests guideline (`docs/guidelines/deterministic-tests.md`).
Shared by sc-runtime's crates and by consumers; use it only as a dev-dependency.

- `HANG_GUARD`: the one hang-guard constant (1800 s). It ends a hung test and is
  never a pass/fail decision on a slow host.
- `virtual_time()`: an injected clock (`Now`) and wait (`Wait`) that advance only
  when the test waits.
- `recv_guarded`: receive with the hang guard as the only deadline; a failure
  reports the state captured so far.
- `await_guarded` (feature `tokio`): the same for a future, on tokio's own clock.
- `child`: a `Command` with exactly the declared environment, nothing inherited.
- `declared_env`: takes the listed names, and only those, from the test
  process's environment, to build a declared environment for `child`.
- `join_guarded`: join a thread with the hang guard as the only deadline; a
  panic in the thread is resumed in the caller.
- `gate()`, `GatePass`, `GateControl`: a test-only signal where production has
  none; the code passes the gate, the test waits for it, checks state and
  releases it. Nothing sleeps or polls.
- `output_guarded`: run a command to completion and return its status and
  output, with the hang guard as the only deadline. On unix the child gets its
  own process group; a hung child and its descendants are killed, the child is
  reaped, and the failure reports the output read so far.
- `HangGuard`: an OS-clock scope watchdog for tests that advance tokio time or
  block native threads; expiry aborts the test process and never decides a
  normal outcome.

Helpers join only when the same helper is used in two places. The crate lives in
the hexide repository and is published to crates.io.
