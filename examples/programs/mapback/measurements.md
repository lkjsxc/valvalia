# Lookup measurements

AMD Ryzen 9 9955HX, Linux x86-64. These are single elapsed nanosecond samples
on a shared machine at the timing checkpoint. Treat small differences and ratios as observations.
The timer covers the trace over a prepared map, including materializing hits
and the optional deep copy. It excludes compilation, input, preparation of
both indexes and printing. The Rust witness uses its own decoder and storage.
All hits, offsets, range ends and counters were checked before comparison.
See the README for the two check commands with `--speed`.

Each workload uses 48 markers. Dense and repeated frames use a single line,
short uses a line per marker and ranges requests all 48 hits four times.
Mode 0 is the full scan, 1 uses both indexes and 2 first copies the map.
Bytes count serialized bundle payload, excluding container overhead.

| Workload | Mode | Interpreter | Native | Ratio | Rust | Digits | Visits | Hits | Bytes | Copied |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| dense | 0 | 78867840 | 6352 | 12416× | 2906 | 288 | 2304 | 48 | 387 | 0 |
| dense | 1 | 23279953 | 3437 | 6773× | 2255 | 288 | 273 | 48 | 387 | 0 |
| dense | 2 | 29186630 | 6892 | 4235× | 4087 | 288 | 273 | 48 | 387 | 387 |
| short | 0 | 131740063 | 6863 | 19196× | 1944 | 192 | 2304 | 48 | 385 | 0 |
| short | 1 | 23640770 | 2154 | 10975× | 551 | 192 | 48 | 48 | 385 | 0 |
| short | 2 | 26186144 | 10640 | 2461× | 4338 | 192 | 48 | 48 | 385 | 385 |
| repeat | 0 | 82236076 | 5610 | 14659× | 3046 | 288 | 2304 | 48 | 387 | 0 |
| repeat | 1 | 13512829 | 1784 | 7574× | 761 | 288 | 5 | 48 | 387 | 0 |
| repeat | 2 | 20797498 | 3126 | 6653× | 2485 | 288 | 5 | 48 | 387 | 387 |
| ranges | 0 | 120176810 | 27201 | 4418× | 1993 | 192 | 192 | 192 | 385 | 0 |
| ranges | 1 | 58796292 | 8285 | 7097× | 1973 | 192 | 216 | 192 | 385 | 0 |
| ranges | 2 | 134847410 | 10951 | 12314× | 3987 | 192 | 216 | 192 | 385 | 385 |

Changing nested iterator loops to direct indexing took the short-line scan
from 407633647 to 131740063 ns interpreted and 36138 to 6863 ns native.
Reusing the previous lookup within an immutable batch cut repeated indexed
visits from 240 to 5 and time from 20543192 to 13512829 ns interpreted
and 2164 to 1784 ns native. An intervening different frame ends reuse.
The [reduced nested iteration](scan.vva) gave 1128 in 400190069 ns
interpreted and 34084 ns native. This comparison isolates no compiler cause.

A later run with the threaded program sources again matched all outputs.
The longest interpreted lookup then was the ranges scan at 183779746 ns,
against 25187 ns native and 2344 ns in Rust. The largest interpreter to native
ratio was on the repeated full scan at 137627443 ns versus 4779 ns.
Timing order can change between runs.
