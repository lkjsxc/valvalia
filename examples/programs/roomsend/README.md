# Room Send

Feed a UTF-8 sheet on standard input. All examples use synthetic clicks or noise.
Run from the repository root with the compiler and its sibling library.

```sh
p=examples/programs/roomsend
mkdir -p target
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out < "$p/fixtures/click.mix"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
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

`mono L` or `mono R` selects one channel of one track. Each output row gives
the wide sum and PCM value. The footer gives frame and clip counts. A tap at
offset j contributes sample × tap at input time + j. The largest product
magnitude is 2²³. At most 64 samples from each of eight tracks reach a given
channel and frame, bounding even partial sums by 2³² in i64. Divide by 256
toward zero after summing and count out-of-range results before clamping.

`stereo` takes one track. It prints wide left, wide right, PCM left, PCM right
per frame, padding the shorter side with zeros. The footer is
`frames COUNT clips LEFT RIGHT`.

`mix` aligns all tracks at their absolute starts, adds in wide integers and
prints the same stereo format. Declaration order does not affect the mix.

`change TRACK FRAME L|R FILTER` selects a declared filter before feeding that
absolute input frame of a declared track. The first sample always uses the
initial pair. Only later samples accept changes, at most one per channel
and frame, 256 per track. Changes can appear out of order. The response of
an earlier sample stays intact. Reproduce the deliberately erased echo with
`python3 -B "$p/check.py" native --through 12 --mutant` or use interpreter.

Every tap schedules a frame even for a zero gain or silent input. Each
constant-response span contributes an exclusive end of last input position
plus tap count. The largest of these ends determines the output, including
initial silence and gaps. Empty tracks contribute no span.

`ring N` uses blocks of 1 to 256 frames. Each track has 64 stereo i64
slots. At time t it adds delays 0 through 63, reads slot t modulo 64,
then clears it. No later input can affect t. Block boundaries preserve all
slots and the exclusive end. Shutdown checks every slot, the emitted count,
the product count and each track's end against the span plan.

`borrow N` resolves just the filter IDs used by each block, alternating
ascending and descending order. It cuts again at the end of input and
drops the sheet, including every filter and sample, before draining.
`audit N` prefixes the same output with table IDs, release time, nonzero
pending channel slots and logical storage counts. In fixtures/audit.mix
one nonzero sum survives, with 128 i64 slots (1024 bytes) per history,
no samples or filter copies retained and peak table payload 304 bytes.
The table uses a fixed 32-word map and three 64-bit words per live row
(ID, address, length). These are payload sizes, excluding the input, scalar
cursors, selection flags, vector headers, allocation overhead and output text.

`workers N` partitions tracks round-robin across four serial workers.
`reverse N` changes reply order. A reply owns its worker ID, absolute start,
wide stereo frames and final marker. A worker sends silence up to a late
start or between its tracks. It retires at the maximum end of all assigned
tracks. The owner validates every reply against the announced interval
and planned ends before publishing a round. The valvalia-only `probe`
controls in controls.vva inject start, repeat, early, length, missing and
retired errors. Python checks their exact codes separately from the shared
Rust audio comparison.

`export` returns one lowercase hex line, starting with a canonical 44-byte
RIFF/WAVE header (PCM, 8000 Hz, two 16-bit channels, 32000 bytes/s).
Each frame is a little-endian signed pair in left/right order. The owner
validates the sheet and computes the final length before constructing the
header. A rejected sheet produces only an error line.

```sh
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/export.mix" > target/click.hex
python3 -c 'from pathlib import Path as P; P("target/click.wav").write_bytes(bytes.fromhex(P("target/click.hex").read_text()))'
```

## Cost and comparison

`cost N` reports input and output end positions, multiply counts by track
and total, accumulator slots for full and ring rendering, then the number
of joined rounds and replies and peak extra i64 slots for messages and the
receiving block. It derives these counts from the validated spans before
rendering. Output strings and allocator overhead are excluded.

The Python oracle gathers terms from the current output time back through
63 earlier instants, looking up the latest change at each input time. The
Rust comparison scatters into a full vector, including for the ordinary
ring commands. Only the Rust timing commands `bench-ring 1` and
`bench-ring 32` switch it to circular storage. The harness times four
512-frame synthetic noise tracks, each using two 32-tap responses switched
every 64 samples. Each timed run checks all 543 results, including the
wide sums. The workload has 131072 products and uses 1086 full or 512 ring
accumulator slots. The harness prints process wall seconds for one
interpreter run (including loading and checking fresh IR) and medians of
five native and Rust launches. It excludes source compilation.

## Ownership checks

Under mistakes/, each `_ok.vva` twin must return 7. The other file must
be rejected at the site and for the reason recorded in mistakes.py.
The harness changes only the entry convention and replaces the parallel
expression with two scoped Rust threads for the Rust comparison.

| File | Refused operation | Passing twin |
| --- | --- | --- |
| local | Return local taps | Return a slice from the caller |
| grow | Extend a table while its view is live | Grow it first |
| expired | Read a view after its block dies | Borrow the longer-lived array |
| slot | Lend one slot exclusively twice | Split the ring before lending |
| publish | Consume one owned block twice | Transfer it once |
| shared | Write the same slice from both arms | Write disjoint slices |
