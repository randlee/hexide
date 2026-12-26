//! The C interface of the made-up `sample` library. All unsafe that talks to it is here.
#![allow(unsafe_code, reason = "the C interface of the sample library")]
use std::ffi::{c_char, c_void};

extern "C" {
    fn sample_open(name: *const c_char, handle: *mut *mut c_void) -> i32;
    fn sample_read(handle: *mut c_void, address: u64, buffer: *mut c_void, size: *mut usize) -> i32;
    fn sample_close(handle: *mut c_void) -> i32;
    fn sample_reset(handle: *mut c_void) -> i32;
}

type FlushFn = unsafe extern "C" fn(*mut c_void) -> i32;

/// A function that newer versions of the library export, looked up by name when it is loaded.
pub struct Extras {
    flush: Option<FlushFn>,
    sync: Option<unsafe extern "C" fn(*mut c_void, u32) -> i32>,
}

impl Extras {
    /// Looks the optional functions up with `find`, which returns the address of an export.
    pub fn load(find: impl Fn(&str) -> Option<FlushFn>) -> Self {
        Self {
            flush: find("sample_flush"),
            sync: by_bytes(b"sample_sync\0"),
        }
    }

    pub fn has_flush(&self) -> bool {
        self.flush.is_some() && self.sync.is_some()
    }
}

/// Stands for a lookup that takes the export's name as bytes with a closing zero.
fn by_bytes<T>(_name: &[u8]) -> Option<T> {
    None
}

fn logged(log: impl Fn(i32), call: impl FnOnce() -> i32) -> i32 {
    let code = call();
    log(code);
    code
}

/// An open handle of the library.
pub struct Sample(*mut c_void);

impl Sample {
    pub fn open(name: &std::ffi::CStr) -> Result<Self, i32> {
        let mut handle = std::ptr::null_mut();
        // SAFETY: `name` ends with a zero byte and `handle` points to a pointer this function owns.
        let code = unsafe { sample_open(name.as_ptr(), &mut handle) };
        if code == 0 { Ok(Self(handle)) } else { Err(code) }
    }

    pub fn read(&mut self, address: u64, out: &mut [u8]) -> Result<usize, i32> {
        let mut size = out.len();
        // SAFETY: the handle is open, and `out` is writable for `size` bytes.
        let code = unsafe { sample_read(self.0, address, out.as_mut_ptr().cast(), &mut size) };
        if code == 0 { Ok(size) } else { Err(code) }
    }

    /// Reads into `out` and reports what went wrong through `log`.
    pub fn read_logged(&mut self, out: &mut [u8], log: impl Fn(i32)) -> usize {
        let mut size = out.len();
        // SAFETY: the handle is open, and `out` is writable for `size` bytes.
        let code = logged(log, || unsafe {
            sample_read(self.0, 0, out.as_mut_ptr().cast(), &mut size)
        });
        if code == 0 { size } else { 0 }
    }

    /// The same, with the comment one statement too early: the report notes it.
    pub fn read_noted(&mut self, out: &mut [u8], log: impl Fn(i32)) -> usize {
        // SAFETY: the handle is open, and `out` is writable for `size` bytes.
        let mut size = out.len();
        let code = logged(log, || unsafe {
            sample_read(self.0, 0, out.as_mut_ptr().cast(), &mut size)
        });
        if code == 0 { size } else { 0 }
    }

    pub fn reset(&mut self) -> i32 {
        unsafe { sample_reset(self.0) }
    }
}

impl Drop for Sample {
    fn drop(&mut self) {
        // SAFETY: the handle came from `sample_open` and is closed once, here.
        unsafe { sample_close(self.0) };
    }
}
