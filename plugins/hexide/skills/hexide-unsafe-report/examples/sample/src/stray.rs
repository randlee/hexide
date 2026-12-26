//! Unsafe code in a module that is not declared for it: the report flags it.

pub fn first(bytes: &[u8]) -> u8 {
    unsafe { *bytes.get_unchecked(0) }
}
