/* Deliberately broken Linux memory API candidate.
 * The observer owns the probes; this file only implements the two operations.
 */
#include <stddef.h>
#include <sys/mman.h>

void *candidate_map_private(size_t length) {
    /* BUG: a child write changes the parent's supposedly private page. */
    return mmap(NULL, length, PROT_READ | PROT_WRITE,
                MAP_SHARED | MAP_ANONYMOUS, -1, 0);
}

int candidate_make_readonly(void *address, size_t length) {
    /* BUG: the interface promises to remove write permission but retains it. */
    return mprotect(address, length, PROT_READ | PROT_WRITE);
}
