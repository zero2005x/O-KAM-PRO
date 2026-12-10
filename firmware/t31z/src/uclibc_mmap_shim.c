/* Minimal uClibc-ng compatibility shim for Ingenic T31Z libimp.a blobs.
 *
 * Ingenic's GCC 4.7.2/uClibc 0.9.33.2 libimp maps /dev/rmem using offsets that
 * are not always page-aligned. Modern uClibc-ng rejects unaligned offsets in
 * mmap() with EINVAL; truncating to the containing 4 KiB page via SYS_mmap2
 * matches the vendor uClibc 0.9.33.2 behavior expected by libimp.a.
 */
#if defined(__mips__) && defined(__linux__)
#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

void *mmap(void *addr, size_t length, int prot, int flags, int fd, off_t offset) {
    unsigned long pgoff = ((unsigned long)(uint32_t)offset) >> 12;
    long r = syscall(SYS_mmap2, addr, length, prot, flags, fd, pgoff);
    if (r < 0 && r > -4096) {
        errno = (int)(-r);
        return MAP_FAILED;
    }
    return (void *)r;
}

void *mmap64(void *addr, size_t length, int prot, int flags, int fd, off64_t offset) {
    unsigned long pgoff = (unsigned long)(((uint64_t)offset) >> 12);
    long r = syscall(SYS_mmap2, addr, length, prot, flags, fd, pgoff);
    if (r < 0 && r > -4096) {
        errno = (int)(-r);
        return MAP_FAILED;
    }
    return (void *)r;
}
#endif
