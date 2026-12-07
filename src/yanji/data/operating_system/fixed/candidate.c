/* Repair after the retained real Linux M failure.
 * Keep the API and observer unchanged; correct mapping and protection flags.
 */
#include <stddef.h>
#include <sys/mman.h>

void *candidate_map_private(size_t length) {
    return mmap(NULL, length, PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
}

int candidate_make_readonly(void *address, size_t length) {
    return mprotect(address, length, PROT_READ);
}
