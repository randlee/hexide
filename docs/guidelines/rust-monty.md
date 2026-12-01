# Rust and Monty (embedded Python-subset hooks)

Status: Proposed. Drafted 1 Dec 2026 from the sc-runtime Monty work; not yet approved. Source: randlee/sc-runtime `origin/develop` @ `ed33cc3`
(2026-12-01), crate `crates/sc-cron`. Paths below are relative to that repo; `file:N` is a
line on origin/develop. Lines marked **inference** are the drafter's reading, not something the sources say.

## 1. What Monty is used for, and when to choose it

- sc-cron embeds Monty as a third hook target, beside a Rust `Job` and a Python module, for
  the same two events (`cron.tick`, `cron.stop`), "aimed at fast trusted hooks"; the default
  build stays Rust plus CPython (docs/plans/phase-b/sprint-b-9-sc-cron-monty-hooks.md:55).
- **Trusted code only.** The source is chosen by the embedding process, is never read from a
  cache file or path, and Monty "is not a sandbox for arbitrary cache-file code" (b-9:174-176).
  ADR-RUN-0013: in-process Monty and custom Rust handlers "are not an isolation boundary for
  hostile code" (docs/architecture.md:2720).
- **vs a subprocess (`monty-pool`).** b-9 uses in-process `monty`, not `monty-pool`: the pool
  is Pydantic's untrusted path (worker subprocesses, crash isolation, parent-side kill); "a
  subprocess pool would spend the process spawn the target exists to avoid". Untrusted
  scripts stay on the CPython target, which has a process-group kill (b-9:152-156).
  Accepted cost: in-process Monty can abort the host on stack overflow or allocator abort,
  the same risk class as a Rust `Job` (b-9:160).
- **vs CPython/PyO3.** The Monty tick "does not start CPython" (architecture.md:2722); a PyO3
  import inside the VM is out of scope (sprint-b-10-sc-cron-monty-host-bridge.md:89).
  The measured gap is in section 4.
- Not used: `monty-pool`, `monty-fs`, `monty-runtime` (architecture.md:2714; enforced by
  cargo-tree gates, b-9:204, b-9:228-229).
- Owner requirement driving the extension seam: "the primary requirement of being able to be
  extensible w/ other apps/calls is supported." (randlee, ANC-028,
  docs/plans/phase-b/anchors.md:1471-1475).

## 2. Where Monty sits in hexide terms

All of this section is **inference** mapped onto cited code.

- **Data, not code, selects the adapter.** The row stores `HookTarget::Monty { source }`
  (program text, capped at `MAX_HOOK_SOURCE_BYTES` = 64 KiB) next to `Rust` and
  `Python { module }` (b-9:63-79, b-9:150). The variant exists even when the feature is off,
  so rows round-trip on any build (b-9:61).
- **The interpreter is a driven adapter.** `monty_run.rs` turns `HookCall` data into a
  `FeedResult` (`Continue | Disable | Delete | Outcome(RunOutcome)`) (monty_run.rs:59-66,
  147-214). The core worker decides stop-then-tick from that value, not the feed
  (b-9:107-112).
- **The host bridge is a port the application fills.** `MontyHostHandler: Send + Sync` is
  the port trait (monty_host.rs:109-133); `MontyHostRegistry` is an immutable value the
  application builds and injects with `Scheduler::with_monty_hosts` (monty_host.rs:141-207;
  scheduler.rs:370-379). Default registry is empty (monty_host.rs:156-159). Script source
  can call registered names but cannot install or replace handlers
  (tests/monty_host_bridge.rs:180-199).
- **CLI adapters are adapters behind that port.** `sc_compose_run` / `atm_run` are opt-in
  `HostEntry::Cli` entries sharing one bounded child driver (monty_host.rs:135-139,
  175-191, 221-236; monty_compose.rs:1-4).
- **Effects arrive as injected values.** Environment is an immutable `EnvironmentSnapshot`
  passed into every feed and every host call (monty_run.rs:140, 431-444;
  monty_host.rs:74-93); the daemon environment is "never read from or written to"
  (monty_host.rs:89-90).

## 3. Patterns actually used in sc-runtime

### 3.1 Host functions: suspend/resume loop
- Drive the REPL with `feed_start` and loop on `ReplProgress` until `Complete`
  (monty_run.rs:349-353, 377-420). `FunctionCall` dispatches to the registry and resumes
  with a JSON-converted return (monty_run.rs:659-705). `NameLookup` is
  `HOST_UNDEFINED`; `ResolveFutures` is denied (monty_run.rs:414-417).
- Host names are bound as `MontyObject::function` values in `NamedValues`, only for
  registered names, plus `__hook` (monty_run.rs:600-610; unit test monty_run.rs:819-829).
- Names are newtyped and validated once: identifier, not `__hook`/`cron_stop`/`cron_tick`,
  no duplicates, else `CronError::InvalidSpec` (monty_host.rs:19-38, 198-207).
- Host calls are denied during source initialization (compile stage)
  (monty_run.rs:395-400; test tests/hook_environment/monty.rs:57-76).
- Values cross the boundary only as JSON shapes: null/bool/int/float/str/list/dict with
  string keys; anything else is `HOST_DENIED` (monty_host.rs:384-450, monty_run.rs:619-633).
  High `u64` ints round-trip via `str(int)` because Monty's accessor is `i64` only
  (monty_host.rs:452-464; commit 2ed1dfe).
- CLI adapters take one non-empty command plus an optional list of strings, no kwargs;
  argv is forwarded with no shell (monty_host.rs:352-373; architecture.md:2718).

### 3.2 Effects: denied by default, injected when allowed
- Production resumes only `Getenv` / `GetEnviron`, from the snapshot; every other
  `OsCall` is `HOST_OS` (monty_run.rs:422-466; architecture.md:2722; test
  tests/hook_environment/monty.rs:42-56).
- Source initialization can read the snapshot (owner: "there should also be the ability to
  set environment variables in a monty script before it runs.", anchors.md:1800-1804; test
  tests/hook_environment/monty.rs:23-24).
- CLI children: `env_clear()` then the snapshot, `stdin` null, explicit cwd, process group
  (Unix) / job object (Windows) (monty_compose.rs:111-142).
- Test-only file access lives behind feature `monty-test-handshake`: `monty_test_os.rs`
  allows `Exists`/`Open`/`WriteText`/`AppendText` only under the temp dir and denies the
  rest with `PermissionError` (monty_test_os.rs:1-4, 20-51, 80-98; Cargo.toml:23-24).
  Production builds never compile it (lib.rs:131-132).
- No network, fs, or time host is provided by sc-cron; any such effect must be an
  application-registered host (inference from monty_run.rs:430-446 and the empty default
  registry).

### 3.3 Resource limits
- Time: `ResourceLimits::max_feed_duration` = remaining row budget (monty_run.rs:476-490,
  273-276); zero budget clamps to 1 ns (monty_run.rs:468-474). A Monty `TimedOut` is
  recorded only when the feed returns a feed-time-limit error, observed at interpreter
  checkpoints; there is no second kill switch (b-9:166; monty_run.rs:539-544).
- The row deadline is also checked before each progress step and before/after every host
  call (monty_run.rs:388-391, 670-678). Host handlers cannot be preempted
  (monty_host.rs:109-113).
- Memory: `max_memory` unset by decision (b-9:172; architecture.md:2714).
- CLI output: `MAX_HOOK_OUTPUT_BYTES` per stream, overflow is `HOST_OUTPUT`
  (monty_compose.rs:156-167, 210-211; test tests/monty_host_bridge.rs:312-323).
- Source size: 64 KiB cap at spec validation and table CHECK (b-9:150).
- Feeds run on tokio's blocking pool via `spawn_blocking` (monty_run.rs:183-199; b-9:136).

### 3.4 Errors as values
- Every failure becomes `FeedDone { session: None, result: Outcome(RunOutcome::Failed(..)) }`
  with a stable `CODE: stage: detail; recovery` string: `HOST_DENIED`, `HOST_UNDEFINED`,
  `HOST_OS`, `HOST_RAISED`, `HOST_REPLY`, `HOST_CALL_FAILED`, `FEED_TASK_FAILED`
  (monty_run.rs:22-34, 774-808). Stage is an enum, label is display only
  (monty_run.rs:68-92).
- Compile errors, syntax errors and missing `cron_stop`/`cron_tick` are
  `CronError::HookFailed` (monty_run.rs:506-510, 519-531; b-9:168).
- Stop replies parse into a typed `StopReplyError` (monty_run.rs:94-116, 562-591).
- CLI adapter failures are a private typed enum with `code()`/`recovery()`
  (`HOST_SPAWN`, `HOST_OUTPUT`, `HOST_TIMEOUT`) and are never parsed from prose
  (monty_compose_common.rs:5-28; architecture.md:2716).
- Values from the environment are redacted before entering any error text
  (monty_run.rs:528-536, 682-693, 740).
- A panicked feed task is re-raised, not converted (monty_run.rs:206).
- Any failure drops the REPL; the next run recompiles (monty_run.rs:546-551;
  tests/monty_hook.rs:674-701).

### 3.5 Composing scripts (`monty_compose`)
- One blocking child driver for both adapters, on the feed thread, with no async bridge
  (monty_compose.rs:1-4; architecture.md:2718).
- Deadline pre-check before spawn; on deadline the group is killed and reaped, and
  `TimedOut` is returned (monty_compose.rs:49-51, 78-86).
- `ChildGuard` kills on every return path, including capture failures; remaining group
  members are killed even after the leader exits (monty_compose.rs:32-38, 93-99).
- Nonzero exit is an ordinary result `{stdout, stderr, exit_code}`; the script decides
  (monty_compose.rs:24-30; monty_host.rs:233-235; docs/sc-cron/monty-generated-example.md:25-30).
- Pipe draining uses reader threads with one bounded collection deadline, and emits
  `COMPOSE_PIPE_DRAIN_TIMEOUT` / `COMPOSE_CHILD_KILL_TIMEOUT` events
  (monty_compose.rs:156-209, 228-258).

### 3.6 Feature gating
- Cargo feature `monty` (off by default) pulls only `monty` and `monty-types` 1.6.0
  (Cargo.toml:21-22, 50-51); every `monty_*` module is `#[cfg(feature = "monty")]`
  (lib.rs:123-130). `HookFailed` recovery text names the feature (error.rs:90-92).
- Feature-off behaviour is tested: a Monty row stores, and launch records `HOOK_FAILED`
  without an interpreter (tests/monty_disabled.rs:1-43).
- Monty test targets use `required-features` so a default `cargo test` does not link the
  interpreter (Cargo.toml:68-80, 87). An earlier dev-dependency leak was fixed in ad11b1d.
- Generated projects expose `monty = ["cron", "sc-cron/monty"]`
  (sprint-b-16-monty-template-examples.md:339; monty-generated-example.md:3-6).

### 3.7 Determinism in tests
- Scheduling time uses a manual clock; the interpreter runs in real time on the blocking
  pool, and tests wait on store writes or a feed watch bounded by `common::WAIT`
  (tests/monty_hook.rs:1-4, 244-253, 273-294).
- `drive_feed` projects the injected clock's remaining budget onto the host clock so a
  manual clock cannot extend a real feed (monty_run.rs:165, 179-182).
- Fixed sleeps were removed from `monty_hook.rs` (fe399e8); the source tree has a no-sleep
  `rg` gate (b-9:230).
- Environment is injected per schedule; tests do not set process env vars (b-9:205;
  b-10:149-150).
- In-flight synchronization uses a temp-dir file handshake (483926c;
  tests/monty_hook.rs:70-80, 255-271).

## 4. Measured facts

Source: `site/reports/benchmark-monty/20261123T012529Z-rand-m5.campaign.json`, host
`rand-m5` (line 4), UTC 2026-11-23T01:25:29Z (line 7), git `549eb9c`, rustc 1.98.1,
release profile, sc-compose 1.9.0, 30 timed iterations per case, status `MEASURED`.
Operator doc: docs/sc-cron/benchmark-monty.md (procedure only; no numbers in it).

| case | ms/run | line | what it is |
|---|---|---|---|
| `cli` | 2.33 | 20 | `sc-compose render` alone, no sc-cron/Monty/Python |
| `py_render` | 14.02 | 36 | fresh `python3 -c` importing PyO3 `sc_compose` per tick |
| `py_hook` | 17.35 | 52 | production `PythonHook` child process |
| `monty` (lab) | 2.16 | 68 | standalone `feed_start` + host resume to the CLI |
| `production_bridge` | 3.51 | 84 | `HookTarget::Monty` via `run_due` -> `sc_compose_run` |

- Subprocess peak RSS: CLI 6.8 MB, Python cases about 17.2 MB. In-process RSS for the Monty
  cases (11.7 / 14.6 MB) "includes cargo test + Monty VM; not an isolated Monty-only
  process" (campaign json lines 64-95).
- Earlier rand-m5 campaigns (2026-11-02, 2026-11-06, rustc 1.96.1) give
  production_bridge 3.48 / 3.51 ms; the 2026-10-28 `Mac` campaign gave 13.74 ms. Historical
  Mac campaigns "do not establish controlled-host release evidence"
  (benchmark-monty.md:65-66). GitHub Actions runners are not regression authority
  (architecture.md:2776).
- Baseline ceilings are null, so results are `MEASURED`, not a performance PASS
  (benchmark-monty.md:61-63).
- **inference:** on this host the Monty path costs about 1.2 ms over the bare CLI and saves
  about 14 ms per tick against the CPython hook.

## 5. Pitfalls and defects found in the history

1. **monty 1.4.0 `call_function` could not resume host functions**; production switched
   to `feed_start` on a one-line snippet (b-10:61-63, 98-101). Current code still calls
   hooks through `cron_stop(__hook)` / `cron_tick(__hook)` snippets (monty_run.rs:593-598).
2. **A benchmark published CPython as Monty.** "an earlier lab resumed `render_template`
   by spawning `python3 -c import sc_compose` and published that as the Monty result"
   (sprint-b-11-benchmark-monty-reports.md:241-243).
3. **Child deadline policy oscillated.** 6595a22 (stall until the child exits) ->
   9feec89 (kill process group at deadline) -> 4ab3a35 (revert) -> 0ba1389 (reapply) ->
   559b127 (stall on `Child::wait` again) -> cccb2a7 (current driver kills at deadline,
   monty_compose.rs:78-86). Two other compose fixes were reverted the same day
   (64e8f54, e4c3439).
4. **Fixed sleeps and busy loops in tests.** 91ae0a5 allowed sleeps in Monty tests; fe399e8
   replaced them with store/feed waits; 483926c replaced a CPU-spin hold with a file
   handshake. The completion outline records the phase-end finding
   (docs/plans/spinoff/monty-hook-completion-outline.md:84-93).
5. **Wall-clock upper bounds were flaky** below the reap window (11eb6d0, FTQ-001/002);
   later bounds were derived from the budget (a16751d).
6. **Default test build linked Monty** through a dev-dependency self-reference (ad11b1d).
7. **Fixed host list vs extensibility.** b-10 hard-coded `render_template`; 14ae364
   narrowed `sc_compose_run` to staged render; the owner anchor then required
   application-registered hosts (anchors.md:1471-1475, 1590), delivered in cccb2a7 with
   no forced staging (architecture.md:2718).
8. **Integer fidelity.** Monty exposes `i64` only; `u64` needed a string path (2ed1dfe;
   monty_host.rs:457-463).
9. **Toolchain coupling.** "monty 1.6 requires rustc 1.98" (35c0d52).
10. **macOS temp paths.** Monty sees `/var/...` while the canonical temp dir is
    `/private/var/...` (monty_test_os.rs:44-49).
11. **Manual clock vs captured deadline.** Stepping the manual clock moves the deadline an
    in-flight feed captured (tests/monty_hook.rs:594-595).

## 6. Open questions (not resolved from the sources)

1. **Real time inside the adapter.** `drive_progress`, `resume_host` and the CLI driver read
   `Instant::now()` directly (monty_run.rs:389, 670, 676; monty_compose.rs:216-227), and
   Monty's own feed limit is wall time. Hexide wants injected time. Should hexide accept
   the interpreter as a real-time edge (inference: no injected clock reaches inside the VM)?
2. **Polling in production code.** `wait_until` polls with `thread::park_timeout` every 2 ms
   (monty_compose.rs:22, 216-227); the `rg` sleep gate (b-9:230) does not match
   `park_timeout`. The ownership commits after 2026-11-29 (c90292e "Drive owned-child
   cleanup from exit events") were not reviewed for whether this driver is next.
3. **Test handshakes still poll.** `HOLD_STOP` loops in Python on a file and
   `wait_hold_file` spins on `yield_now` (tests/monty_hook.rs:71-80, 255-271). Does this
   meet hexide's "no polling" test rule?
4. **"Set" vs "read" environment.** ANC-041's quoted words say "set environment variables
   in a monty script" (anchors.md:1802); the anchor and code deliver read-at-init, and
   write-through `os.environ` mutation "remains unsupported until Monty exposes set/unset
   OS calls" (architecture.md:2904-2906).
5. **Typed host I/O.** Owner: "typed in/out - save the idea as a 'research later' todo in
   PRD." (docs/prd/sc-runtime-prd.md:143). Hosts are JSON-only today; should hexide
   require typed ports?
6. **Feed-time accounting during host calls.** ADR says `ResourceTracker` pauses VM
   feed-time accounting during host suspension (architecture.md:2722); not checked
   against Monty source.
7. **REPL state across ticks** (module globals survive, b-9:93, 105) is mutable state
   outside the store; how does it fit "one source of truth"?
8. **Untrusted scripts.** No sc-runtime case uses `monty-pool`; no memory limit exists.
   The guideline cannot say from evidence when hexide should require isolation.
9. **Stale benchmark label.** The latest campaign's lab case text still says `render_template`
   and "Lab only (not production sc-cron yet)" (campaign json lines 64-79), though
   `render_template` is no longer a product host (monty-generated-example.md:51-52).
10. No commit or doc gives a rationale for Monty's syntax limits or for which Python
    features hook authors may rely on.
