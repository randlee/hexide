# Deterministic tests: the flaky-test ban and how to meet it

Status: Proposed. Drafted 30 Nov 2026 from the owner's direction; not yet approved. The four code examples were compiled and their five tests run once together (Rust 2021, tokio 1.54.1, tokio-util 0.7.20).

Hexide: hexagonal architecture (ports and adapters) with onion-style layering, plus four rules: flat layers, data over code, errors as values, one source of truth.

## The rule

A test's result depends only on the code under test and the inputs the test declares. A test that can pass and fail on the same commit is a defect in the test or in the design, and is fixed, never retried, skipped or given a longer timeout.

This follows from default 7: effects reach core code as injected values. A test supplies its own values for those effects, so nothing real is left to vary.

## What a test must not depend on

| Source of flakiness | Instead |
|---|---|
| Real time (`Instant::now`, the wall clock) | an injected clock the test controls |
| Sleeping to "let something happen" | an event: a channel, a join, a condition the code signals |
| A wait with no deadline | every wait has a deadline, and reaching it is a failure with a message |
| The network, or a real external service | an injected sender, or a loopback server the test owns, bound to port 0 |
| The ambient environment (variables, home directory, the user's keychain) | the environment is passed in as a value; the test builds it |
| Fixed or shared paths | a unique temporary directory per test, removed at the end |
| Thread or task scheduling order | assert on results, not on interleavings; where order matters, the code enforces it and the test waits on the signal |
| Randomness | an injected source, seeded by the test |
| Other tests' leftovers (statics, global loggers, shared databases) | no shared mutable state between tests; a global that must exist is initialised once and never asserted on |

## Pattern: time as an injected value (sync)

The code takes the clock and the wait as values. The test's clock moves only when the test's wait is called, so a retry loop with long holdoffs runs in microseconds and always the same way.

```rust
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

pub type Now = Arc<dyn Fn() -> Instant + Send + Sync>;
pub type Wait = Arc<dyn Fn(Duration) -> Result<(), Cancelled> + Send + Sync>;

pub struct Cancelled;

/// Code under test: never calls Instant::now or thread::sleep itself.
pub fn retry_after(now: &Now, wait: &Wait, delay: Duration) -> Result<Instant, Cancelled> {
    wait(delay)?;
    Ok(now())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A clock that advances only when `wait` is called.
    fn virtual_time() -> (Now, Wait) {
        let base = Instant::now(); // read once, as an origin; never compared with real time
        let elapsed = Arc::new(Mutex::new(Duration::ZERO));
        let read = elapsed.clone();
        let now: Now = Arc::new(move || base + *read.lock().unwrap());
        let wait: Wait = Arc::new(move |d| {
            *elapsed.lock().unwrap() += d;
            Ok(())
        });
        (now, wait)
    }

    #[test]
    fn waits_the_full_delay() {
        let (now, wait) = virtual_time();
        let start = now();
        let end = retry_after(&now, &wait, Duration::from_secs(3600)).ok().unwrap();
        assert_eq!(end - start, Duration::from_secs(3600));
    }
}
```

## Pattern: cancellation as an event (sync)

A cancel is a signal the waiter is blocked on, not a flag polled between sleeps. The test cancels and then joins; it never sleeps to "give the thread time".

```rust
use std::sync::mpsc;
use std::time::Duration;

/// Returns true when cancelled, false when the timeout passed.
pub fn wait_or_cancel(cancel: &mpsc::Receiver<()>, timeout: Duration) -> bool {
    !matches!(cancel.recv_timeout(timeout), Err(mpsc::RecvTimeoutError::Timeout))
}

#[test]
fn cancel_ends_the_wait_at_once() {
    let (tx, rx) = mpsc::channel();
    let worker = std::thread::spawn(move || wait_or_cancel(&rx, Duration::from_secs(3600)));
    tx.send(()).unwrap();
    assert!(worker.join().unwrap()); // the join is the wait; no sleep
}
```

## Pattern: time and cancellation in async code (tokio)

Use the runtime's own test clock; do not build another. With the clock paused, time advances only when the test advances it or when every task is idle, so timers fire in a fixed order.

Needs tokio's `test-util` feature as a dev-dependency, and `tokio-util` for the cancellation token.

```rust
use std::time::Duration;
use tokio_util::sync::CancellationToken;

/// Returns true when cancelled, false when the delay passed.
pub async fn hold_off(delay: Duration, cancel: &CancellationToken) -> bool {
    tokio::select! {
        _ = cancel.cancelled() => true,
        _ = tokio::time::sleep(delay) => false,
    }
}

#[tokio::test(start_paused = true)]
async fn holds_off_for_the_delay() {
    let cancel = CancellationToken::new();
    let started = tokio::time::Instant::now();
    assert!(!hold_off(Duration::from_secs(3600), &cancel).await);
    let elapsed = started.elapsed(); // virtual time
    assert!(elapsed >= Duration::from_secs(3600) && elapsed < Duration::from_secs(3601));
}

#[tokio::test(start_paused = true)]
async fn cancel_ends_the_hold_off() {
    let cancel = CancellationToken::new();
    let task = tokio::spawn({
        let cancel = cancel.clone();
        async move { hold_off(Duration::from_secs(3600), &cancel).await }
    });
    cancel.cancel();
    let cancelled = tokio::time::timeout(Duration::from_secs(5), task).await;
    assert!(matches!(cancelled, Ok(Ok(true)))); // the timeout is a deadline, not a delay
}
```

## Pattern: the environment and the filesystem as values

```rust
use std::collections::BTreeMap;

/// Code under test takes the environment; it never calls std::env::var.
pub fn api_key(environment: &BTreeMap<String, String>, name: &str) -> Option<String> {
    environment.get(name).filter(|v| !v.is_empty()).cloned()
}

#[test]
fn an_empty_value_is_absent() {
    let environment = BTreeMap::from([("KEY".to_string(), String::new())]);
    assert_eq!(api_key(&environment, "KEY"), None);
}
```

For files, each test creates its own temporary directory and passes the path in. A test never writes to a fixed path, the home directory or the repository.

## What reviewers flag

- A call to the real clock, a sleep, the environment or the network inside a test or inside core code.
- A wait, join or receive with no deadline.
- A retry, rerun or quarantine of a failing test; a raised timeout given as a fix.
- An assertion on elapsed real time.

## Open

- Whether projects share a small test-support crate (a virtual clock, a recording sender, a temporary-directory helper). Under default 17 it is justified once the same helper exists in two crates. For async code the runtime's test clock already is that helper. Not decided.
