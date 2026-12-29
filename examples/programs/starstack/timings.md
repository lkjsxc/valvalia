# Star Stack kernel comparison

One observation per case on devmain (AMD Ryzen 9 9955HX, Linux x86-64,
container cw-3230e6f51d9e4388b92118f0), 2026-12-29. Compiler 68b1964e6
with its adjacent library, `run --no-store`, rustc 1.97.0 with `-O`.
Use the [timing commands](README.md#kernel-measurements). Results on this
shared host include scheduling noise. The native intervals are short.
These figures establish neither a throughput guarantee nor a speed threshold.

Each input has twelve 5×5 frames at radius 1 and tolerance 5. The three
scenes are blanks, a translating star pattern on a nonuniform background
and one noise hit among otherwise blank frames. There are 891 score terms
in each run. Monotonic intervals exclude compilation, parsing, calibration,
mapping winners to layers, counting work, rendering and validation. Separate
serial intervals include producing the winning shifts or all 300 summaries.
Rust's scoped worker starts before its timers. Its rolling algorithm scans
all 256 bins. The valvalia histogram skips empty bins using a bitmap.

Times are nanoseconds, in alignment / sorting / rolling order. Ratios
divide interpreter time by native time in that same order. Rust numbers
come from the native comparison invocation.

| Scene | W | Interpreter | Native | Rust | Ratios |
| --- | ---: | --- | --- | --- | --- |
| blank | 2 | 383153944 / 263178090 / 209166419 | 41929 / 28514 / 23434 | 5391 / 6483 / 13325 | 9138 / 9230 / 8926 |
| drift | 2 | 372303587 / 235126859 / 185373314 | 38823 / 19677 / 18715 | 4679 / 5340 / 14528 | 9590 / 11949 / 9905 |
| noise | 2 | 393515332 / 247558861 / 225066946 | 43332 / 19777 / 16912 | 3056 / 4949 / 10830 | 9081 / 12518 / 13308 |
| blank | 12 | 416847343 / 725055382 / 177796817 | 37129 / 52558 / 15259 | 4548 / 8686 / 10901 | 11227 / 13795 / 11652 |
| drift | 12 | 425766258 / 589491509 / 162468854 | 39063 / 49242 / 16541 | 3697 / 11211 / 13496 | 10899 / 11971 / 9822 |
| noise | 12 | 402059434 / 745714691 / 222568391 | 39003 / 53250 / 16121 | 4298 / 9498 / 11061 | 10308 / 14004 / 13806 |

The first version built a Vec per output pixel and called the library's
merge sort through `sort_unstable`. The window bound permits insertion
sorting in a fixed 64-byte array while gathering the values. This avoids
per-pixel heap allocation. Equal samples require no moves. Reverse-sorted
input can still take quadratic work, bounded by 2,016 shifts per pixel.
The tests include a descending window of 64 samples.

Both columns below show sorting before → after in nanoseconds.

| Scene | W | Resident | Inspection bytes | Interpreter | Native |
| --- | ---: | ---: | ---: | --- | --- |
| blank | 2 | 50 | 648 | 499937361 → 263178090 | 93576 → 28514 |
| drift | 2 | 45 | 593 | 453796289 → 235126859 | 70422 → 19677 |
| noise | 2 | 50 | 648 | 587097750 → 247558861 | 77556 → 19777 |
| blank | 12 | 300 | 3888 | 1521478720 → 725055382 | 279734 → 52558 |
| drift | 12 | 243 | 3261 | 1585755730 → 589491509 | 222207 → 49242 |
| noise | 12 | 295 | 3833 | 1840740736 → 745714691 | 252373 → 53250 |

The 7,400 logical histogram bytes cover 25 pixels with 256 byte counts,
four 64-bit occupancy words and one 64-bit total each. Inspection counts
24 bytes per active layer (frame, two shifts, score), one presence byte per
slot and 11 bytes per covered sample (sensor index and three byte values).
These field sizes exclude padding, vectors, allocator metadata, pending
changes, the fixed reference and interpreter storage.

[The 21-line reduction](fixtures/rebuild.vva) retains the original growing
window and Vec sort. It returned 13,615 on both engines, in 1,388,119,711 ns
and 228,098 ns respectively. It times just the loop. The full before and
after tables use identical inputs and independent checks.

```sh
V="$VALVALIA_COMPILER"
for engine in interpreter native; do
    "$V" run examples/programs/starstack/fixtures/rebuild.vva --no-store --library-dir "${V%/*}/library" --engine "$engine" --grant clock --grant out
done
```
