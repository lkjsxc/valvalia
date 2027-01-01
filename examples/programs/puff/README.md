# puff

Scan a raw DEFLATE stream, then use its measured length as the output
limit for a second pass. This is the stdin path of Mark Adler's
[pufftest.c](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/contrib/puff/pufftest.c)
translated to valvalia. The pure [decoder](puff.vva) is the existing
[translation of puff.c](../../puff/puff.vva). The program directory
carries the same module locally. The comparison checks byte identity
with that source and the [zlib licence](LICENSE).

## Run

From the repository root, use a valvalia executable and its matching
library. The example below feeds the stored bytes `OK` and a newline.

```sh
P=examples/programs/puff
V=${VALVALIA_COMPILER:-"$PWD/target/valvalia"}
L=${VALVALIA_LIBRARY_DIR:-"$PWD/library"}
export VALVALIA_COMPILER="$V" VALVALIA_LIBRARY_DIR="$L"
printf '\001\003\000\374\377OK\n' |
    "$V" run "$P" --engine interpreter --no-store --library-dir "$L" -- -w
```

With no options the program prints the uncompressed size and any unused
input count to stderr. Add `-w` to write the bytes to stdout after a
successful scan. A failed scan writes no plaintext. The process returns
puff's signed error modulo 256. An empty input or a bad option exits 3.

Use `-NNN` to skip a decimal number of bytes before scanning. The last
skip wins. This accepts whole unsigned 32-bit numbers. For a gzip
member with a plain ten-byte header, `-10 -w` leaves its eight trailer
bytes unused. No header or checksum validation takes place. Use the
[other puff example](../../puff/README.md) for gzip validation.

The [program](program.vva) requests arguments, stdin, stdout, stderr
and exit status. It takes no filename. Reading buffers all input, and
writing retains the full expansion. The scan keeps only the decoder
state and counts. Available memory and the runtime's allocation limits
still apply. Exercise short output buffers through the function check
below. The C driver's `-f` test can write an uninitialized buffer tail
and is omitted.

## Reproduce the comparison

Use Python 3.10 or later with zlib, a C99 compiler and a Linux host.
Continue in the same shell. The two new directories must be outside
the checkout and allow executing binaries. The [input reader](corpus.py)
fetches five files from zlib 1.4 and verifies the SHA-256 values in
[PURPOSE.md](PURPOSE.md) before use. Subsequent checks work offline.

```sh
B=$(mktemp -d "$HOME/puff.XXXXXXXX")
UP="$B/upstream"
python3 -B "$P/corpus.py" "$UP"
cc -std=c99 -Wall -Wextra -O2 "$UP/puff.c" "$UP/pufftest.c" -o "$B/original"
cc -std=c99 -Wall -Wextra -O2 -fPIC -shared "$UP/puff.c" -o "$B/puff.so"
"$V" check "$P" --no-store --library-dir "$L"
"$V" test "$P" --jobs 1 --no-store --library-dir "$L"
"$V" ir "$P" --no-store --library-dir "$L" -o "$B/main.vvair"
"$V" build "$B/main.vvair" --grant args --grant input --grant out \
    --grant errors --grant status --no-store --library-dir "$L" -o "$B/native"
python3 -B "$P/check.py" "$UP" "$B"
```

The 183 named cases include all 19 upstream Makefile vectors,
`zeros.raw`, four other raw inputs, eight gzip members from this
repository and 151 generated inputs. Seed 1951 covers six compressor
settings, multi-block streams, padding, damaged bits and truncations.
A fixed-code stream exercises all length and distance symbols. Its
first match reads back 32,768 bytes. Removing one byte of available
history must produce error −11. Some compression settings give
identical bytes on small inputs.

[The oracle](oracle.py) calls unmodified C puff for a scan and a
bounded decode. For every nonempty success it also tries a buffer one
byte short. It covers the upstream `-f` cases by passing a half-size
limit directly to puff. It cross-checks acceptance, consumed input
and all successful bytes with Python zlib. A positive puff code leaves
both length arguments unchanged. Two C buffers with different initial
fills reveal the prefix actually written on such a retry.

[The comparison](check.py) checks both engines against those calls,
the original C driver on every case plus eight command-line controls,
and five batch framing controls. It compares exit status and both streams
byte for byte and checks that each working directory remains empty.
`$B/comparison.json` records hashes, call results and counts. The
per-command timeout defaults to 600 seconds. Set
`VALVALIA_PUFF_TIMEOUT_SECONDS` to change it.

For the direct calls, `--batch` reads one or more frames. Each has a
little-endian 32-bit input size and output limit followed by the raw
input. A limit of 4294967295 requests a scan. The reply is a line of
four decimal integers separated by spaces (code, input length, output
length, bytes written), then exactly the written bytes. Bad framing
exits 3 and leaves earlier replies intact.

## Check the wrong version and measure

```sh
python3 -B "$P/mutant.py" prepare "$B"
"$V" build "$B/mutant" --no-store --library-dir "$L" -o "$B/mutant-native"
python3 -B "$P/mutant.py" check "$B"
python3 -B "$P/measure.py" "$UP" "$B"
```

[The mutant](mutant.py) always copies a match from one byte back.
On `ABC` repeated 128 times it must succeed with the same size and
diagnostic as C. The byte comparison must reject it on both engines.
The unmodified twins must match.

[Timing](measure.py) checks the compared artifacts and runs each command
on six shared inputs. It discards one warmup per command and input, then
uses every ordering of C, native and interpreter once. Elapsed time
includes process startup and I/O, plus loading and checking valvalia IR
for the interpreter. Compilation is separate. Every answer is checked.
`$B/measurements.json` records host, samples, medians, median absolute
deviations and ranges.
