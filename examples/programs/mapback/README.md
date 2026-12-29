# Map Back

Run from the repository root with VALVALIA_COMPILER set to the valvalia binary,
its library beside it and rustc on PATH.

```sh
"$VALVALIA_COMPILER" run examples/programs/mapback/main.vva --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out < examples/programs/mapback/sample.in
python3 -B examples/programs/mapback/check.py interpreter --through 12
python3 -B examples/programs/mapback/check.py native --through 12
```

Send one command per LF-delimited record. Each reply ends with a line containing
a single dot. A number is up to seven decimal digits followed by a comma.
A string is its decimal byte length, a colon and exactly that many UTF-8 bytes
without LF. A list starts with an element count. No whitespace is implicit.
Errors identify zero-based byte offsets in a record.

* `I` takes a build ID, bundle and frame list and describes them. A bundle is
  its path, ordered source and name string lists, generated line length list
  and mappings string. Each frame contains bundle path, line and column.
  Positions start at zero, with columns supplied in UTF-16 units. Strings
  are opaque. No files are opened and no positions converted.

The owner reads up to 2 MiB, then writes at most 8 MiB of complete replies
plus a terminal limit error. IDs and paths have 1–128 bytes. Tables have
up to 256 entries of 0–256 bytes. Each bundle has 1–4096 lines and up to
65536 mapping bytes. Positions and lengths are at most 1000000.
A trace has up to 1024 frames. The Rust witness shares the input reader.

`N` takes a string and a byte split and reads one signed VLQ across both parts.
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
on those ranges in first-use order. Separate indexes may spell the same name.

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
Rejected batches leave prior answers intact, except cancellation releases the
whole trace. Reply errors locate the frame base, offending number or slot.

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
belongs to valvalia. Use `--part values` and `--part ownership` to run the
two groups separately.
