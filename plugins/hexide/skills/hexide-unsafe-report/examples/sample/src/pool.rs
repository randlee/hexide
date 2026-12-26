//! A block of memory that a driver writes into through a raw pointer.
#![allow(unsafe_code, reason = "a memory primitive: a block shared with a driver")]

pub struct Block {
    base: *mut u8,
    len: usize,
}

// SAFETY: the block owns its memory, and nothing else holds the pointer.
unsafe impl Send for Block {}

impl Block {
    pub fn new(len: usize) -> Self {
        let memory = vec![0u8; len].into_boxed_slice();
        Self { base: Box::into_raw(memory).cast(), len }
    }

    pub fn bytes(&self) -> &[u8] {
        // SAFETY: `base` points to `len` initialised bytes that live as long as `self`.
        unsafe { std::slice::from_raw_parts(self.base, self.len) }
    }
}

impl Drop for Block {
    fn drop(&mut self) {
        // SAFETY: `base` and `len` are those of the boxed slice made in `new`.
        drop(unsafe { Box::from_raw(std::ptr::slice_from_raw_parts_mut(self.base, self.len)) });
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn a_block_reads_back_zero() {
        let block = super::Block::new(4);
        let first = unsafe { *block.base };
        assert_eq!(first, 0);
    }
}

/// Counts what it hands out, to show an `unsafe fn` whose contract is the trait's.
pub struct Counting;

// SAFETY: every call goes to `System` with the arguments it was given.
unsafe impl std::alloc::GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: std::alloc::Layout) -> *mut u8 {
        // SAFETY: the caller's contract for `alloc` is `System`'s.
        unsafe { std::alloc::System.alloc(layout) }
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: std::alloc::Layout) {
        // SAFETY: the caller's contract for `dealloc` is `System`'s.
        unsafe { std::alloc::System.dealloc(ptr, layout) }
    }
}
