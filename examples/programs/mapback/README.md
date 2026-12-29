# Map Back

Map Back resolves minified stack frames and finds every generated range for
a breakpoint. It reads the mappings field and its tables directly. The
examples use local input only.

Run from the repository root with VALVALIA_COMPILER set to the valvalia binary,
its library beside it and rustc on PATH.

```sh
"$VALVALIA_COMPILER" run examples/programs/mapback/main.vva --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out --grant threads=2 < examples/programs/mapback/sample.in
python3 -B examples/programs/mapback/check.py interpreter --through 13
python3 -B examples/programs/mapback/check.py native --through 13
```

The [breakpoint example](breakpoints.in) has [expected output](breakpoints.out).
It resolves two frames, asks for the range twice with different limits and
prints the generated coverage.

```sh
p=examples/programs/mapback
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out --grant threads=2 < "$p/breakpoints.in" | diff -u "$p/breakpoints.out" -
```

The [sample](sample.in) uses the input inspection command. Replace the first
letter with `F` for the stack trace. Its first frame maps to `a.ts` at 0,0.
The second is unmapped because the marker at generated column two wins.

```sh
sed 's/^I/F/' examples/programs/mapback/sample.in | \
  "$VALVALIA_COMPILER" run examples/programs/mapback/main.vva --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter \
  --grant input --grant out --grant threads=1
mkdir -p target
rustc --edition 2021 -O examples/programs/mapback/witness.rs -o target/mapback-rust
sed 's/^I/F/' examples/programs/mapback/sample.in | target/mapback-rust
```

## Records

Send one command per LF-delimited record. Each reply ends with a line containing
a single dot. A number is up to seven decimal digits followed by a comma.
A string is its decimal byte length, a colon and exactly that many UTF-8 bytes
without LF. A list starts with an element count. No whitespace is implicit.
Input errors identify zero-based byte offsets in a record. Output spells
paths and names literally, so spaces inside a spelling can make a printed row
ambiguous to a machine. The input length fields keep such strings distinct.

`I` takes a build ID, bundle and frame list and describes them. A bundle is
its path, ordered source and name string lists, generated line length list
and mappings string. Each frame contains bundle path, line and column.
Positions start at zero, with columns supplied in UTF-16 units. Strings
are opaque. No files are opened and no positions converted.

The owner reads up to 2 MiB, then writes at most 8 MiB of complete replies
plus a terminal limit error. IDs and paths have 1–128 bytes. Tables have
up to 256 entries of 0–256 bytes. Each bundle has 1–4096 lines and up to
65536 mapping bytes. Positions and lengths are at most 1000000.
A trace has up to 1024 frames. The Rust witness shares the input reader
and implements `I N S D F R Q`. It decodes complete strings and splits
frame lookups across a scoped thread and the caller.

## Decoding and lookups

`N` takes a string of up to 64 bytes and a byte split and reads one signed VLQ across both parts.
Use the base64 alphabet in order, little-endian groups of five bits, bit 5 for
continuation and bit 0 of the whole value for sign. Magnitudes above 1000000,
negative zero and redundant groups fail. Decoder offsets are mapping-relative.

`S` takes a bundle and prints the line, byte offset and raw fields for each
segment. Commas separate segments with one, four or five numbers. Semicolons
separate lines including empty ones. The segment limit is 8192 per bundle.

`D` takes a bundle and prints each segment's byte offset, generated line and
column, then source index, original line, column and optional name index when
present. A single field switches mapping off. Only the generated column resets
at a new line. All table indexes start at zero.

`F` takes the same fields as `I` and resolves the frames in submission order.
Each row starts with its ordinal, followed by `unknown`, `outside`, `unmapped`
or the exact source index, spelling, original line and column, optionally name
index and spelling. A marker starts at its own column and stops just before the
next marker on that line. Use `--mutation` with either check command to verify
the unmapped-marker control in a temporary source copy.

`R` takes a bundle and a list of up to 256 queries. Each gives an exact source
index, original line, column and exclusive generated column limit (use 1000000
for no clipping). Each answer lists generated line, start, exclusive end and
optional name index and spelling in generated order. Missing indexes have no
matches. A reply can contain up to 16384 ranges in total.

`G` and `B` answer `F` and `R` with binary searches in generated and original
order. `L` accepts `R` input and lists the distinct name indexes and spellings
on those ranges in first-use order, up to 16384 names in a reply.
Separate indexes may spell the same name.

`E` takes a bundle and an exclusive column limit. Its generated coverage
listing includes empty lines. Each interval gives start, end, mapping byte
offset and the same label as `F`. An implicit prefix has offset `-`.
The final counts cover mapped units, explicit unmapped units and prefixes.
It checks both endpoints of each nonempty interval and audits the original
index against every mapped marker.

## Builds and trace lifetime

A session spans one invocation. `+` installs a build ID and list of 1–16
bundles atomically. `>` submits a trace number, current build ID and frame list.
`!` completes a number, `-` cancels it and `=` reports state. The `live` row
counts resident builds, their total serialized bundle bytes and pending traces.
Only pending traces retain superseded builds. Up to 128 build IDs and 4096
trace numbers may be used once each, with at most 128 traces pending.

`C` takes a list of 1–4 decoder jobs. Each is a bundle followed by a list of
up to 1024 nondecreasing byte ends reaching its mapping length. Equal cuts
supply empty chunks. Each slot reports round, start, consumed end, batch size
and `more`, `end` or a mapping error. EOF gets a separate round. Successful
slots also print `D` output. This command never changes the installed build.

`*` submits like `>` but deep-copies its snapshot for comparison (262144
serialized bytes total copy budget). `live` includes each copy separately.
`T` takes a trace number, slot count (1–4), next frame count and delivery mode.
It buffers checked answers in order until complete. Modes 0 and 1 deliver in
slot or reverse order. Test modes 2–9 omit or repeat a slot, change the build,
trace or round, cancel before acceptance, or change or repeat a frame.
Modes 10 and 11 remove a frame or change a slot. These controls target the
first slot. A row mutation needs a row in that slot and mode 11 needs two slots.
Rejected batches leave prior answers intact, except cancellation releases the
whole trace. Reply errors locate the frame base, offending number or slot.

## Scoped workers

Use `P` for the same request and output as `C`, and `W` for the same as `T`.
With two slots each calls `std::task::spawn` and joins the returned worker
once. Other widths use `std::slice::par_for_each`. The main entry has only
`input`, `out` and `threads`. Supply `--grant threads=N` for a concurrency
limit independent of the slot count. Omission selects serial scheduling.
Worker closures own their mutable decoder or frame group and borrow the
read-only jobs or build. All I/O happens at the owner.

* `J` begins a staged installation with a build ID followed by the jobs of
  `P`, with unique bundle paths. Use `j` for serial. Only one can be staged.
  `A` accepts the ID and expected round (starting at zero) and advances once.
  It reports the next round, active slots and largest segment batch so far.
  The final round installs the complete build. A decode failure discards
  the candidate. `X` takes the same fields to abort.
* `H` takes a live build ID, bundle path and query list. `K` substitutes a
  pending trace number for the ID. They print ranges and names together,
  up to 8192 ranges. `Z` takes an ID, path and exclusive limit to show
  coverage in a live build.
* `M` uses the fields of `W` but delays delivery after the join. Use `m` for
  serial. The reply contains the trace number, sequence and largest frame
  batch. `Y` takes trace number, sequence and expected build ID. It consumes
  the queued reply even if stale. Reissuing a round invalidates the previous
  one. Up to 16 replies and 4096 rows fit. Only the pending trace pins the
  build. Cancelling it can release the last pin even with answers queued.
* `V` takes a pending trace number. It shows its sequence, accepted frame
  count, attempts per worker and queued frame windows. After a rejected
  delivery the workers keep their attempts. The trace keeps its old cursor.

## Measurements and checks

`Q` takes mode 0 (full scan), 1 (index) or 2 (copy and index), a bundle,
frame list and query list. It reports digit count, markers or index entries
inspected, mapped hits, serialized bundle bytes and bytes copied for this
trace. Each hit has request number, mapping byte offset and range end (zero
for frames). At most 100000 scan steps and 16384 possible range hits.
Use `--speed` with either check command for timed inputs. The timing-only
entry also needs `--grant clock`.
See [workloads and measurements](measurements.md).

Checks run the program and generate six pairs in `target/mapback/ownership`.
One edit in each pair returns a local segment, grows a borrowed line, drops
a table too soon, stores a view of a temporary name, reads a moved chunk or
loses the right to join. Rust checks the first five. The join obligation
belongs to valvalia. Run the cumulative checks in shorter parts as follows.

```sh
for engine in interpreter native; do
  for part in values ownership threads; do
    python3 -B examples/programs/mapback/check.py "$engine" --through 13 --part "$part"
  done
  python3 -B examples/programs/mapback/check.py "$engine" --through 13 --mutation
  python3 -B examples/programs/mapback/check.py "$engine" --through 13 --speed
done
python3 -B examples/programs/mapback/check.py native --through 13 --part sample
```

The thread check inspects fresh valvalia IR, runs the serial transcript and
compares the same answers for grants 1, 2 and 4 with 1–4 logical slots.
Use `--width N` with `--part threads` or `--part sample` to select one grant.
The native sampler checks all outputs while polling Linux task counts.
See [worker state and delivery](rounds.md).
