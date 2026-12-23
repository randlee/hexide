//! Test tools for patterns the Hexide architecture documents. Each item
//! implements a pattern a Hexide document endorses; the first set comes from the
//! deterministic-tests guideline (`docs/guidelines/deterministic-tests.md` in the
//! hexide repository).
//!
//! A test's result depends only on the code under test and the inputs the test
//! declares. This crate holds the pieces every such test needs: the one hang
//! guard ([`HANG_GUARD`], and the [`HangGuard`] scope watchdog), a virtual clock,
//! guarded waits that report what they captured ([`recv_guarded`],
//! [`join_guarded`], [`output_guarded`], and `await_guarded` with the `tokio`
//! feature), a test-only signal ([`gate`]), and a child process command with a
//! declared environment ([`child`], [`declared_env`]). Use it only as a
//! dev-dependency.
//!
//! For async code, use tokio's own paused clock (`#[tokio::test(start_paused = true)]`)
//! in core tests; this crate does not build another. A paused clock must never
//! be used over real I/O (a subprocess, pipe or socket): the runtime advances
//! past an idle task waiting on it and the guard fires at once.

use std::collections::BTreeMap;
use std::fmt::Debug;
use std::io::Read;
use std::process::{Command, Output, Stdio};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex, PoisonError};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

/// Ends a hung test. Far above any expected duration; never a pass/fail decision
/// on a slow host. The one definition for every crate that uses this crate.
pub const HANG_GUARD: Duration = Duration::from_secs(1800);

/// Reads the injected clock.
pub type Now = Arc<dyn Fn() -> Instant + Send + Sync>;

/// Waits for a duration on the injected clock, or reports cancellation.
pub type Wait = Arc<dyn Fn(Duration) -> Result<(), Cancelled> + Send + Sync>;

/// The wait was cancelled before its duration passed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Cancelled;

/// A clock that advances only when its `Wait` is called. Both halves are
/// virtual: a wait never blocks on a real timer.
#[must_use]
pub fn virtual_time() -> (Now, Wait) {
    let base = Instant::now(); // an origin only; never compared with real time
    let elapsed = Arc::new(Mutex::new(Duration::ZERO));
    let read = Arc::clone(&elapsed);
    let now: Now = Arc::new(move || base + *read.lock().unwrap_or_else(PoisonError::into_inner));
    let wait: Wait = Arc::new(move |duration| {
        *elapsed.lock().unwrap_or_else(PoisonError::into_inner) += duration;
        Ok(())
    });
    (now, wait)
}

/// Receives the next value, with the hang guard as the only deadline. A hang or
/// a dropped sender fails the test and reports `captured`, the state seen so far.
///
/// # Panics
///
/// When nothing arrives within [`HANG_GUARD`] or every sender is dropped.
pub fn recv_guarded<T>(receiver: &Receiver<T>, captured: &dyn Debug) -> T {
    match receiver.recv_timeout(HANG_GUARD) {
        Ok(value) => value,
        Err(RecvTimeoutError::Timeout) => {
            panic!("hang guard: nothing received after {HANG_GUARD:?}; captured {captured:?}")
        }
        Err(RecvTimeoutError::Disconnected) => {
            panic!("every sender dropped before a value arrived; captured {captured:?}")
        }
    }
}

/// Awaits `future`, with the hang guard as the only deadline. Under a paused
/// clock the guard is virtual and costs nothing; never use a paused clock when
/// `future` waits on real I/O.
///
/// # Panics
///
/// When `future` is still pending after [`HANG_GUARD`].
#[cfg(feature = "tokio")]
pub async fn await_guarded<F: Future>(future: F, captured: &dyn Debug) -> F::Output {
    match tokio::time::timeout(HANG_GUARD, future).await {
        Ok(output) => output,
        Err(_) => panic!("hang guard: still pending after {HANG_GUARD:?}; captured {captured:?}"),
    }
}

/// A command for `program` with exactly `environment`: nothing is inherited
/// from the test process, so a host change cannot leak into the child.
#[must_use]
pub fn child(program: &str, environment: &BTreeMap<String, String>) -> Command {
    let mut command = Command::new(program);
    command.env_clear().envs(environment);
    command
}

/// Takes `names` from the test process's own environment, skipping any that are
/// unset, to build a declared environment for [`child`]. Only the listed names
/// reach the child.
#[must_use]
pub fn declared_env(names: &[&str]) -> BTreeMap<String, String> {
    names
        .iter()
        .filter_map(|name| {
            std::env::var(name)
                .ok()
                .map(|value| ((*name).to_string(), value))
        })
        .collect()
}

/// Joins `handle`, with the hang guard as the only deadline. A panic in the
/// thread is resumed in the caller.
///
/// # Panics
///
/// When the thread is still running after [`HANG_GUARD`], or when it panicked.
pub fn join_guarded<T: Send + 'static>(handle: JoinHandle<T>, captured: &dyn Debug) -> T {
    join_within(handle, HANG_GUARD, captured)
}

/// [`join_guarded`] with an injectable guard, so the hang path is testable.
fn join_within<T: Send + 'static>(
    handle: JoinHandle<T>,
    guard: Duration,
    captured: &dyn Debug,
) -> T {
    let (sender, receiver) = mpsc::channel();
    // The joiner is detached on a hang; the test fails at the guard either way.
    std::thread::spawn(move || {
        let _ = sender.send(handle.join());
    });
    match receiver.recv_timeout(guard) {
        Ok(Ok(value)) => value,
        Ok(Err(payload)) => std::panic::resume_unwind(payload),
        Err(RecvTimeoutError::Timeout) => {
            panic!("hang guard: thread still running after {guard:?}; captured {captured:?}")
        }
        Err(RecvTimeoutError::Disconnected) => {
            panic!("joiner thread ended without a result; captured {captured:?}")
        }
    }
}

/// The code side of a [`gate`]: marks that the code reached the gate, then
/// holds until the test releases it.
#[derive(Clone)]
pub struct GatePass {
    entered: Sender<()>,
    release: Arc<Mutex<Receiver<()>>>,
}

impl GatePass {
    /// Signals the test that the code is at the gate, then blocks until
    /// [`GateControl::release`]. Call it from the test hook in the code under test.
    ///
    /// # Panics
    ///
    /// When the test never releases the gate within [`HANG_GUARD`], or drops
    /// its [`GateControl`] first.
    pub fn pass(&self) {
        let _ = self.entered.send(());
        let release = self.release.lock().unwrap_or_else(PoisonError::into_inner);
        recv_guarded(&release, &"gate: waiting for the test to release");
    }
}

/// The test side of a [`gate`].
pub struct GateControl {
    entered: Receiver<()>,
    release: Sender<()>,
}

impl GateControl {
    /// Waits until the code has reached the gate, with the hang guard as the
    /// only deadline.
    ///
    /// # Panics
    ///
    /// When the code never reaches the gate within [`HANG_GUARD`].
    pub fn wait_entered(&self, captured: &dyn Debug) {
        recv_guarded(&self.entered, captured);
    }

    /// Lets one waiting (or the next) [`GatePass::pass`] through.
    pub fn release(&self) {
        let _ = self.release.send(());
    }
}

/// A test-only signal where production has none: the code calls
/// [`GatePass::pass`] at the point under test, and the test waits for it with
/// [`GateControl::wait_entered`], checks state, then calls
/// [`GateControl::release`]. Nothing sleeps or polls.
#[must_use]
pub fn gate() -> (GatePass, GateControl) {
    let (entered_tx, entered_rx) = mpsc::channel();
    let (release_tx, release_rx) = mpsc::channel();
    (
        GatePass {
            entered: entered_tx,
            release: Arc::new(Mutex::new(release_rx)),
        },
        GateControl {
            entered: entered_rx,
            release: release_tx,
        },
    )
}

/// Runs `command` to completion and returns its exit status and output, with
/// the hang guard as the only deadline. Standard input is closed; output and
/// error are captured. On unix the child starts in its own process group, so
/// the hang path kills the child and every descendant still in that group.
///
/// # Panics
///
/// When the program cannot start, or when it is still running after
/// [`HANG_GUARD`]: then the process and its descendants are killed (on unix,
/// its process group; on Windows, its process tree), the child is reaped, and
/// the panic reports
/// `captured` and the output read so far.
pub fn output_guarded(command: Command, captured: &dyn Debug) -> Output {
    output_within(
        command,
        HANG_GUARD,
        |done| done.recv_timeout(HANG_GUARD).is_err(),
        captured,
    )
}

/// [`output_guarded`] with its two guards injected, so each hang path is
/// testable. `hung` runs on a watchdog thread with a receiver that gets a value
/// once the child exits; it returns true to declare the child hung, and the
/// child is then killed and reaped. `reader_guard` bounds the pipe readers
/// after that: a descendant that inherited a pipe and still holds it fails the
/// test at that guard instead of hanging. The descendant is not killed.
fn output_within(
    mut command: Command,
    reader_guard: Duration,
    hung: impl FnOnce(&Receiver<()>) -> bool + Send + 'static,
    captured: &dyn Debug,
) -> Output {
    #[cfg(unix)]
    std::os::unix::process::CommandExt::process_group(&mut command, 0);
    let mut process = command
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap_or_else(|error| {
            panic!("could not start {command:?}: {error}; captured {captured:?}")
        });
    let stdout = Arc::new(Mutex::new(Vec::new()));
    let stderr = Arc::new(Mutex::new(Vec::new()));
    let readers = [
        read_all(process.stdout.take(), Arc::clone(&stdout)),
        read_all(process.stderr.take(), Arc::clone(&stderr)),
    ];
    let (done_tx, done_rx) = mpsc::channel::<()>();
    let pid = process.id();
    let watchdog = std::thread::spawn(move || {
        let hung = hung(&done_rx);
        if hung {
            kill_tree(pid);
        }
        hung
    });
    let status = process.wait();
    let _ = done_tx.send(());
    let hung = watchdog.join().unwrap_or(true);
    // A descendant that inherited the pipes keeps them open after the child
    // exits; the joins share the guard, so that fails at the guard, not forever.
    for reader in readers {
        join_within(
            reader,
            reader_guard,
            &"reading child output: a descendant still holds the pipe",
        );
    }
    let stdout = take(&stdout);
    let stderr = take(&stderr);
    if hung {
        panic!(
            "hang guard: process still running at its guard; captured {captured:?}; stdout {:?}; stderr {:?}",
            String::from_utf8_lossy(&stdout),
            String::from_utf8_lossy(&stderr)
        );
    }
    let status = status.unwrap_or_else(|error| {
        panic!("waiting for the process failed: {error}; captured {captured:?}")
    });
    Output {
        status,
        stdout,
        stderr,
    }
}

fn read_all(
    source: Option<impl Read + Send + 'static>,
    into: Arc<Mutex<Vec<u8>>>,
) -> JoinHandle<()> {
    std::thread::spawn(move || {
        let Some(mut source) = source else { return };
        let mut chunk = [0_u8; 8192];
        while let Ok(read) = source.read(&mut chunk) {
            if read == 0 {
                break;
            }
            into.lock()
                .unwrap_or_else(PoisonError::into_inner)
                .extend_from_slice(&chunk[..read]);
        }
    })
}

fn take(buffer: &Arc<Mutex<Vec<u8>>>) -> Vec<u8> {
    std::mem::take(&mut *buffer.lock().unwrap_or_else(PoisonError::into_inner))
}

/// Hang path only: ends the process the guard gave up on.
fn kill_tree(pid: u32) {
    // On unix the child leads its own process group (pgid == pid): the negative
    // pid signals the whole group.
    #[cfg(unix)]
    let _ = Command::new("kill")
        .args(["-KILL", "--", &format!("-{pid}")])
        .status();
    #[cfg(windows)]
    let pid = pid.to_string();
    #[cfg(windows)]
    let _ = Command::new("taskkill")
        .args(["/PID", &pid, "/T", "/F"])
        .status();
}

/// An OS-clock scope guard for tests that advance Tokio time or block native threads.
/// Expiry aborts the test process; it never determines a normal test outcome.
pub struct HangGuard {
    cancel: Option<std::sync::mpsc::Sender<()>>,
    worker: Option<std::thread::JoinHandle<()>>,
}
impl HangGuard {
    /// Starts the failure-only OS watchdog.
    ///
    /// # Panics
    /// Panics if the watchdog thread cannot be started.
    #[must_use]
    pub fn new() -> Self {
        let (cancel, cancelled) = std::sync::mpsc::channel();
        let worker = std::thread::spawn(move || {
            // A paused-clock regression may keep yielding forever; only a hang aborts, never a normal test outcome.
            if matches!(
                cancelled.recv_timeout(HANG_GUARD),
                Err(std::sync::mpsc::RecvTimeoutError::Timeout)
            ) {
                eprintln!("test scope hung for 1800 seconds");
                std::process::abort();
            }
        });
        Self {
            cancel: Some(cancel),
            worker: Some(worker),
        }
    }
}
impl Drop for HangGuard {
    fn drop(&mut self) {
        if let Some(cancel) = self.cancel.take() {
            let _ = cancel.send(());
        }
        if let Some(worker) = self.worker.take() {
            worker.join().expect("hang guard thread");
        }
    }
}

impl Default for HangGuard {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsStr;
    use std::sync::mpsc;

    #[test]
    fn virtual_time_advances_only_by_the_waits() {
        let (now, wait) = virtual_time();
        let start = now();
        assert_eq!(wait(Duration::from_secs(3600)), Ok(()));
        assert_eq!(wait(Duration::from_secs(60)), Ok(()));
        assert_eq!(now() - start, Duration::from_secs(3660));
    }

    #[test]
    fn recv_guarded_returns_the_value_sent() {
        let (sender, receiver) = mpsc::channel();
        let worker = std::thread::spawn(move || sender.send(7_u32));
        assert_eq!(recv_guarded(&receiver, &"waiting for the worker"), 7);
        assert_eq!(worker.join().ok(), Some(Ok(())));
    }

    #[test]
    #[should_panic(expected = "every sender dropped before a value arrived; captured \"lines: 2\"")]
    fn recv_guarded_reports_the_captured_state_when_the_sender_drops() {
        let (sender, receiver) = mpsc::channel::<u32>();
        drop(sender);
        recv_guarded(&receiver, &"lines: 2");
    }

    #[test]
    fn child_sees_only_the_declared_environment() {
        let environment = BTreeMap::from([("PATH".to_string(), "/usr/bin".to_string())]);
        let command = child("tool", &environment);
        let envs: Vec<_> = command.get_envs().collect();
        assert_eq!(envs, [(OsStr::new("PATH"), Some(OsStr::new("/usr/bin")))]);
    }

    #[cfg(feature = "tokio")]
    #[tokio::test(start_paused = true)]
    async fn await_guarded_returns_the_output() {
        let output = await_guarded(async { 5_u8 }, &"nothing").await;
        assert_eq!(output, 5);
    }

    #[cfg(feature = "tokio")]
    #[tokio::test(start_paused = true)]
    #[should_panic(expected = "hang guard: still pending after 1800s; captured \"state: idle\"")]
    async fn await_guarded_fails_a_hung_future_at_the_virtual_guard() {
        await_guarded(std::future::pending::<()>(), &"state: idle").await;
    }
    #[test]
    fn declared_env_takes_only_the_listed_names_that_are_set() {
        // PATH is set in every test process; the second name is not.
        let declared = declared_env(&["PATH", "HEXIDE_TESTING_UNSET_NAME"]);
        assert_eq!(declared.keys().collect::<Vec<_>>(), ["PATH"]);
        assert_eq!(declared["PATH"], std::env::var("PATH").unwrap_or_default());
    }

    #[test]
    fn join_guarded_returns_the_thread_result() {
        let handle = std::thread::spawn(|| 11_u8);
        assert_eq!(join_guarded(handle, &"worker"), 11);
    }

    #[test]
    #[should_panic(expected = "worker failed")]
    fn join_guarded_resumes_the_thread_panic() {
        let handle = std::thread::spawn(|| -> u8 { panic!("worker failed") });
        join_guarded(handle, &"worker");
    }

    #[test]
    fn gate_holds_the_code_until_the_test_releases_it() {
        let (pass, control) = gate();
        let (progress_tx, progress) = mpsc::channel();
        let worker = std::thread::spawn(move || {
            progress_tx.send("before").ok();
            pass.pass();
            progress_tx.send("after").ok();
        });
        assert_eq!(recv_guarded(&progress, &"worker start"), "before");
        control.wait_entered(&"worker at gate");
        // The worker signalled that it is held, so "after" cannot have been sent.
        assert!(progress.try_recv().is_err());
        control.release();
        assert_eq!(recv_guarded(&progress, &"worker released"), "after");
        join_guarded(worker, &"worker");
    }

    #[test]
    #[should_panic(expected = "every sender dropped before a value arrived")]
    fn gate_pass_fails_when_the_test_drops_its_control() {
        let (pass, control) = gate();
        drop(control);
        pass.pass();
    }

    #[cfg(unix)]
    #[test]
    fn output_guarded_returns_status_and_both_streams() {
        let mut command = child("/bin/sh", &declared_env(&["PATH"]));
        command.args(["-c", "echo out; echo err >&2; exit 3"]);
        let output = output_guarded(command, &"sh");
        assert_eq!(output.status.code(), Some(3));
        assert_eq!(output.stdout, b"out\n");
        assert_eq!(output.stderr, b"err\n");
    }

    #[test]
    #[should_panic(expected = "could not start")]
    fn output_guarded_fails_when_the_program_is_missing() {
        output_guarded(
            child("/nonexistent/hexide-testing-program", &BTreeMap::new()),
            &"missing",
        );
    }

    #[cfg(unix)]
    #[test]
    fn output_within_kills_a_hung_process_group_and_reports_its_output() {
        // The child starts a descendant that holds stdout, records its pid,
        // prints, then signals through a FIFO; the watchdog declares the hang
        // on that event, never on a clock.
        let base = std::env::temp_dir().join(format!("hexide-testing-{}-hung", std::process::id()));
        let fifo = base.with_extension("fifo");
        let pid_file = base.with_extension("pid");
        let _ = std::fs::remove_file(&fifo);
        let made = Command::new("mkfifo").arg(&fifo).status();
        assert!(made.is_ok_and(|status| status.success()), "mkfifo failed");
        let mut command = child("/bin/sh", &declared_env(&["PATH"]));
        command
            .args([
                "-c",
                "sleep 600 & echo $! > \"$1\"; echo started; : > \"$0\"; exec sleep 600",
            ])
            .arg(&fifo)
            .arg(&pid_file);
        let signal = fifo.clone();
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            output_within(
                command,
                HANG_GUARD,
                move |_| std::fs::read(&signal).is_ok(),
                &"sleeper",
            )
        }));
        let _ = std::fs::remove_file(&fifo);
        let pid = std::fs::read_to_string(&pid_file).unwrap_or_default();
        let _ = std::fs::remove_file(&pid_file);
        let pid = pid.trim().to_string();
        assert!(
            !pid.is_empty(),
            "the child did not record the descendant pid"
        );
        // The readers saw end of file, so the descendant has exited; it may
        // still be an unreaped zombie of init, which `ps` shows as state Z.
        let state = Command::new("ps")
            .args(["-o", "stat=", "-p", &pid])
            .output();
        let state = state.map(|out| String::from_utf8_lossy(&out.stdout).trim().to_string());
        let alive = state
            .as_deref()
            .is_ok_and(|state| !state.is_empty() && !state.starts_with('Z'));
        if alive {
            let _ = Command::new("kill").args(["-KILL", &pid]).status(); // never leak it
        }
        assert!(!alive, "descendant {pid} survived the hang kill: {state:?}");
        let payload = result.expect_err("expected the hang guard to fail");
        let message = payload
            .downcast_ref::<String>()
            .cloned()
            .unwrap_or_default();
        assert_eq!(
            message,
            "hang guard: process still running at its guard; captured \"sleeper\"; stdout \"started\\n\"; stderr \"\""
        );
    }

    #[cfg(unix)]
    #[test]
    fn output_within_fails_at_the_reader_guard_when_a_descendant_holds_the_pipe() {
        // The child exits at once; its background sleep keeps stdout open, so
        // the readers cannot finish. The watchdog waits for the exit event. The
        // child writes the sleep's pid to a file before it exits, so the file is
        // complete when the reader guard fails, and the test kills exactly it.
        let pid_file = std::env::temp_dir().join(format!(
            "hexide-testing-{}-descendant.pid",
            std::process::id()
        ));
        let mut command = child("/bin/sh", &declared_env(&["PATH"]));
        command
            .args(["-c", "sleep 600 & echo $! > \"$0\"; echo done"])
            .arg(&pid_file);
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            output_within(
                command,
                Duration::ZERO,
                |done| done.recv().is_err(),
                &"background",
            )
        }));
        let pid = std::fs::read_to_string(&pid_file).unwrap_or_default();
        let _ = std::fs::remove_file(&pid_file);
        let pid = pid.trim();
        assert!(
            !pid.is_empty(),
            "the child did not record the descendant pid"
        );
        let killed = Command::new("kill").args(["-KILL", pid]).status();
        assert!(
            killed.is_ok_and(|status| status.success()),
            "kill {pid} failed"
        );
        let payload = result.expect_err("expected the reader guard to fail");
        let message = payload
            .downcast_ref::<String>()
            .cloned()
            .unwrap_or_default();
        assert_eq!(
            message,
            "hang guard: thread still running after 0ns; captured \"reading child output: a descendant still holds the pipe\""
        );
    }
}
