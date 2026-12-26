/* A made-up C library, for the tests of the unsafe report. */
#include <stddef.h>
#include <stdint.h>

int32_t sample_open(const char *name, void **handle);
int32_t sample_read(void *handle, uint64_t address, void *buffer, size_t *size);
int32_t sample_close(void *handle);
int32_t sample_version(char *buffer, size_t *size);
