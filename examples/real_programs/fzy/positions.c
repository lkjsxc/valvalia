// Read NUL-delimited candidates and ask upstream fzy for each backtrace.
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "match.h"

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    size_t positions[MATCH_MAX_LEN];
    size_t n = strlen(argv[1]), capacity = 0;
    char *text = NULL;
    while (getdelim(&text, &capacity, 0, stdin) >= 0) {
        if (!*text || !has_match(argv[1], text)) continue;
        score_t score = match_positions(argv[1], text, positions);
        printf("%f", score);
        if (score != SCORE_MIN) {
            for (size_t i = 0; i < n; i++) printf(" %zu", positions[i]);
        }
        putchar('\n');
    }
    free(text);
    return !feof(stdin) || ferror(stdin) || fflush(stdout) != 0;
}
