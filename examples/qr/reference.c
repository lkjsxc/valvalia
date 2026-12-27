// Linked to Project Nayuki's C library. demo.inc is qrcodegen-demo.c up to
// the definition of printQr. Keep its original doSegmentDemo verbatim.
#define main demo_main
#include "demo.inc"
#undef main

static void printQr(const uint8_t qr[]) {
    int size = qrcodegen_getSize(qr);
    putchar(size);
    int byte = 0, bits = 0;
    for (int y = 0; y < size; y++) {
        for (int x = 0; x < size; x++) {
            byte |= qrcodegen_getModule(qr, x, y) << bits;
            if (++bits == 8) {
                putchar(byte);
                bits = byte = 0;
            }
        }
    }
    if (bits)
        putchar(byte);
}

static void binary(int len, int level, int lo, int hi, int mask, bool boost) {
    uint8_t scratch[qrcodegen_BUFFER_LEN_MAX], qr[qrcodegen_BUFFER_LEN_MAX];
    for (int i = 0; i < len; i++)
        scratch[i] = (uint8_t)(i * 197);
    if (qrcodegen_encodeBinary(scratch, len, qr, level, lo, hi, mask, boost))
        printQr(qr);
    else
        putchar(0);
}

int main(void) {
    binary(17, 0, 1, 1, 3, false);
    binary(18, 0, 1, 1, 3, false);
    for (int mask = -1; mask < 8; mask++) {
        binary(7, 0, 1, 1, mask, false);
        binary(7, 0, 1, 1, mask, true);
    }
    binary(0, 1, 1, 1, 1, false);
    binary(18, 0, 1, 2, 5, true);
    binary(77, 2, 7, 7, 6, false);
    binary(256, 0, 1, 10, 0, false);
    binary(2953, 0, 1, 40, 7, false);
    binary(2954, 0, 1, 40, 7, false);
    doSegmentDemo();
    return fflush(stdout) == EOF || ferror(stdout);
}
