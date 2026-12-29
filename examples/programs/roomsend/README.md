# Room Send

Feed a UTF-8 sheet on standard input. All examples use synthetic clicks or noise.
Run from the repository root with the compiler and its sibling library.

```sh
p=examples/programs/roomsend
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$p/fixtures/click.mix"
python3 -B "$p/check.py" interpreter --through 1
python3 -B "$p/check.py" native --through 1
rustc --edition=2021 -O "$p/reference.rs" -o target/room-ref
target/room-ref < "$p/fixtures/click.mix"
```

The first line is the command. `inspect` prints the rate, filters in declaration
order and tracks with zero-based filter IDs. Subsequent lines contain ASCII
whitespace-separated fields. Blank lines are allowed. Declare a filter before use.

* `filter NAME TAP ...` gives 1 to 64 signed gains in 256ths, −256 through 256.
* `track NAME START LEFT RIGHT [SAMPLE ...]` gives a nonnegative absolute frame
  (0 to 4095), two filter names and up to 1024 signed 16-bit mono samples at 8 kHz.

Names are 1 to 24 ASCII letters, digits or underscores, unique within kind.
At most 32 filters, eight tracks and 4096 output frames per sheet. A batch of
up to 131072 bytes can contain several sheets (up to 65536 bytes each)
separated by LF, three hyphens and LF. Errors are `error LINE CODE` with
one-based sheet lines or zero for whole-input and size errors. Only the
input and out grants are used.
