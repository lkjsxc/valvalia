// Test adapter for the unmodified, separately downloaded C codec.
#define QOI_IMPLEMENTATION
#define QOI_NO_STDIO
#include <qoi.h>
#include <limits.h>
#include <stdio.h>

static int read_input(unsigned char **buf) {
    int capacity = 8192, used = 0;
    *buf = malloc(capacity);
    if (!*buf) return -1;
    for (;;) {
        int n = (int)fread(*buf + used, 1, capacity - used, stdin);
        if (!n) return ferror(stdin) ? -1 : used;
        used += n;
        if (used == capacity) {
            if (capacity == INT_MAX) return -1;
            capacity = capacity > INT_MAX / 2 ? INT_MAX : capacity * 2;
            unsigned char *next = realloc(*buf, capacity);
            if (!next) return -1;
            *buf = next;
        }
    }
}

// Only the comparison driver supplies arguments. Check the byte count
// before calling qoi_encode, which has no input length parameter.
int main(int argc, char **argv) {
    unsigned char *input;
    int size = read_input(&input);
    if (size < 0) {
        free(input);
        return 2;
    }
    qoi_desc desc;
    int length = 0;
    void *output = NULL;
    if (argc == 6 && !strcmp(argv[1], "encode")) {
        desc.width = strtoul(argv[2], NULL, 10);
        desc.height = strtoul(argv[3], NULL, 10);
        desc.channels = strtoul(argv[4], NULL, 10);
        desc.colorspace = strtoul(argv[5], NULL, 10);
        if (desc.width && desc.height && desc.height <= INT_MAX / desc.width &&
            (desc.channels == 3 || desc.channels == 4) &&
            (size_t)desc.width * desc.height * desc.channels == (size_t)size) {
            output = qoi_encode(input, &desc, &length);
        }
    } else if ((argc == 2 || argc == 3) && !strcmp(argv[1], "decode")) {
        int channels = argc == 3 ? atoi(argv[2]) : 0;
        output = qoi_decode(input, size, &desc, channels);
        if (output) {
            length = desc.width * desc.height * (channels ? channels : desc.channels);
        }
    }
    free(input);
    if (!output) {
        fputs("qoi: invalid input\n", stderr);
        return 1;
    }
    size_t written = fwrite(output, 1, length, stdout);
    free(output);
    return written == (size_t)length && fflush(stdout) == 0 ? 0 : 2;
}
