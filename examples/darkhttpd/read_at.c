// Linux x86-64 prototype for the two operations missing from ReadFile.
// One confined session per regular file. Descriptor 5 is the granted root.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int transfer(int fd, void *data, size_t len) {
    char *p = data;
    while (len) {
        ssize_t n = fd == 0 ? read(fd, p, len) : write(fd, p, len);
        if (n <= 0) return 0;
        len -= n;
        p += n;
    }
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 2 || !*argv[1] || strchr(argv[1], '/')) return 1;
    int fd = openat(5, argv[1], O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    struct stat st;
    uint64_t info[2] = {UINT64_MAX, 0};
    if (fd >= 0 && fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_mtime >= 0) {
        info[0] = st.st_size;
        info[1] = st.st_mtime;
    }
    char op;
    if (!transfer(0, &op, 1) || op != '?' || !transfer(1, info, sizeof info)) return 1;
    if (info[0] == UINT64_MAX) return 0;
    uint64_t request[2];
    char buf[16384];
    while (transfer(0, request, sizeof request)) {
        uint64_t pos = request[0], left = request[1];
        if (pos > info[0] || left > info[0] - pos || left > sizeof buf) return 1;
        while (left) {
            ssize_t n = pread(fd, buf, left, pos);
            if (n <= 0 || !transfer(1, buf, n)) return 1;
            pos += n;
            left -= n;
        }
    }
    return 0;
}
