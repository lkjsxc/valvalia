# Short Tape

Each line starts a motion counter at zero. `a` adds one, `ab` adds ten and
`bc` resets it. Use `|` between nonempty chunks. A tape can contain up to
24 bytes excluding separators. An empty line gives `[] 0`. An invalid line
gives `error` and the next line starts fresh. LF ends a line. File EOF also
ends a final unterminated line.

## Demo

From the repository root, with `valvalia` on PATH or `VALVALIA_COMPILER`
set to the compiler executable, run

```sh
dir=examples/programs/shorttape
"${VALVALIA_COMPILER:-valvalia}" run "$dir/main.vva" --engine interpreter \
    --grant input --grant out < "$dir/demo.in"
```

```text
[a,bc,a,ab] 11
[ab] 10
[a,bc] 0
error
[] 0
error
```

The first line is `ab|ca|ab`. Committing `ab` at the first separator would
strand the `c`. Only `bc` can consume that `c`, so the first two commands
must be `a,bc`. At the end of the line, the last `ab` is a jump.

[The decoder](main.vva) calls `next_byte()` for an owned `Option<u8>`.
The driver keeps the [suspended turn](../../../docs/language.md#suspended-functions)
at a separator. It resumes the request with `Some(byte)` when data arrives
and `None` at line end. Only `ab` needs a third byte to decide. If that
byte is anything except `c`, the decoder uses it to start the next command.
The output stays private until the whole line succeeds.

## Check

```sh
python3 examples/programs/shorttape/check.py interpreter
python3 examples/programs/shorttape/check.py native
```

[The oracle](check.py) tries every exact segmentation of each complete
tape. It checks the [demo input](demo.in) and [output](demo.out), all 32
chunkings of `abcaab`, all 40 unsplit strings through length three over
`a,b,c`, and 14 more rows covering boundaries and errors. The last `ab`
has no trailing LF. Each engine receives the 92 rows in one run.
