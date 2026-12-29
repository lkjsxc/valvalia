# Decoder measurements

Stage 11 on the shared devmain host, 2026-12-29. These measurements
precede the extra checks and routing options for joined workers. The
compiler was built from 8b827a09f. Rust 1.97 used -O. Reproduce the final workload with the
[check command](README.md#reproduce-the-timings). Each cell is one
observation in nanoseconds. I/N divides the interpreter interval by the
native interval. Use the Rust run paired with the native check.

With a byte at a time, many small quoted-printable leaves in 64-byte
chunks cost 196,348 ns natively. Consuming complete tokens directly
reduced that observation to 52,869 ns. For one large quoted-printable
leaf in 4,096-byte chunks, the interpreter changed from 2,295,447,803 ns
to 404,504,019 ns. The streaming decoder still handles tails, padding,
soft breaks and faults. The sizes, output digests and counters agreed.
Different scheduling and contention can affect both runs.

## Complete tokens with streaming fallback

| Shape | Chunk | Input | Output | Passes | Batches | Empty | Finishes | Peak | Interpreter ns | Native ns | Rust ns | I/N |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| base64-small | 65536 | 4608 | 3402 | 36 | 18 | 0 | 18 | 3402 | 576999153 | 52519 | 28374 | 10986.5 |
| base64-small | 64 | 4608 | 3402 | 90 | 72 | 0 | 18 | 3402 | 716097335 | 59191 | 42510 | 12098.1 |
| base64-small | 4096 | 4608 | 3402 | 36 | 18 | 0 | 18 | 3402 | 577124979 | 34335 | 22843 | 16808.6 |
| base64-large | 65536 | 4608 | 3402 | 2 | 1 | 0 | 1 | 3402 | 300291554 | 18235 | 17092 | 16467.9 |
| base64-large | 64 | 4608 | 3402 | 73 | 72 | 0 | 1 | 3402 | 549150473 | 48320 | 30127 | 11364.9 |
| base64-large | 4096 | 4608 | 3402 | 3 | 2 | 0 | 1 | 3402 | 409425316 | 20067 | 14016 | 20402.9 |
| base64-uneven | 65536 | 4608 | 3402 | 8 | 4 | 0 | 4 | 3402 | 412606882 | 22623 | 15599 | 18238.4 |
| base64-uneven | 64 | 4608 | 3402 | 76 | 72 | 0 | 4 | 3402 | 598571716 | 49573 | 29536 | 12074.6 |
| base64-uneven | 4096 | 4608 | 3402 | 8 | 4 | 0 | 4 | 3402 | 498753951 | 20970 | 15499 | 23784.2 |
| quoted-printable-small | 65536 | 4608 | 1584 | 36 | 18 | 0 | 18 | 1584 | 415626164 | 29775 | 7995 | 13958.9 |
| quoted-printable-small | 64 | 4608 | 1584 | 90 | 72 | 0 | 18 | 1584 | 604581805 | 52869 | 16200 | 11435.5 |
| quoted-printable-small | 4096 | 4608 | 1584 | 36 | 18 | 0 | 18 | 1584 | 516378049 | 28423 | 7364 | 18167.6 |
| quoted-printable-large | 65536 | 4608 | 1584 | 2 | 1 | 0 | 1 | 1584 | 346168640 | 13675 | 6092 | 25314.0 |
| quoted-printable-large | 64 | 4608 | 1584 | 73 | 72 | 0 | 1 | 1584 | 694443179 | 40085 | 9457 | 17324.3 |
| quoted-printable-large | 4096 | 4608 | 1584 | 3 | 2 | 0 | 1 | 1584 | 404504019 | 26290 | 5761 | 15386.2 |
| quoted-printable-uneven | 65536 | 4608 | 1584 | 8 | 4 | 0 | 4 | 1584 | 417632306 | 17212 | 5801 | 24264.0 |
| quoted-printable-uneven | 64 | 4608 | 1584 | 76 | 72 | 0 | 4 | 1584 | 665909735 | 43020 | 10250 | 15479.1 |
| quoted-printable-uneven | 4096 | 4608 | 1584 | 8 | 4 | 0 | 4 | 1584 | 277185125 | 17463 | 6582 | 15872.7 |

## Original byte loop

| Shape | Chunk | Input | Output | Passes | Batches | Empty | Finishes | Peak | Interpreter ns | Native ns | Rust ns | I/N |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| base64-small | 65536 | 4608 | 3402 | 36 | 18 | 0 | 18 | 3402 | 1661355962 | 99476 | 25929 | 16701.1 |
| base64-small | 64 | 4608 | 3402 | 90 | 72 | 0 | 18 | 3402 | 1875466973 | 108604 | 36719 | 17268.9 |
| base64-small | 4096 | 4608 | 3402 | 36 | 18 | 0 | 18 | 3402 | 1735350443 | 83737 | 21320 | 20723.8 |
| base64-large | 65536 | 4608 | 3402 | 2 | 1 | 0 | 1 | 3402 | 1581127961 | 68017 | 15910 | 23246.1 |
| base64-large | 64 | 4608 | 3402 | 73 | 72 | 0 | 1 | 3402 | 1794487384 | 102182 | 27852 | 17561.7 |
| base64-large | 4096 | 4608 | 3402 | 3 | 2 | 0 | 1 | 3402 | 1868233830 | 69780 | 13405 | 26773.2 |
| base64-uneven | 65536 | 4608 | 3402 | 8 | 4 | 0 | 4 | 3402 | 1395091343 | 72906 | 15318 | 19135.5 |
| base64-uneven | 64 | 4608 | 3402 | 76 | 72 | 0 | 4 | 3402 | 1479881629 | 99346 | 28002 | 14896.2 |
| base64-uneven | 4096 | 4608 | 3402 | 8 | 4 | 0 | 4 | 3402 | 1755512339 | 70993 | 15439 | 24728.0 |
| quoted-printable-small | 65536 | 4608 | 1584 | 36 | 18 | 0 | 18 | 1584 | 1918121517 | 183935 | 7624 | 10428.3 |
| quoted-printable-small | 64 | 4608 | 1584 | 90 | 72 | 0 | 18 | 1584 | 1987191744 | 196348 | 11672 | 10120.8 |
| quoted-printable-small | 4096 | 4608 | 1584 | 36 | 18 | 0 | 18 | 1584 | 1919233592 | 181570 | 7254 | 10570.2 |
| quoted-printable-large | 65536 | 4608 | 1584 | 2 | 1 | 0 | 1 | 1584 | 2243418379 | 166983 | 5730 | 13435.0 |
| quoted-printable-large | 64 | 4608 | 1584 | 73 | 72 | 0 | 1 | 1584 | 2150365481 | 186440 | 9027 | 11533.8 |
| quoted-printable-large | 4096 | 4608 | 1584 | 3 | 2 | 0 | 1 | 1584 | 2295447803 | 168145 | 5089 | 13651.6 |
| quoted-printable-uneven | 65536 | 4608 | 1584 | 8 | 4 | 0 | 4 | 1584 | 2249757616 | 169508 | 5500 | 13272.3 |
| quoted-printable-uneven | 64 | 4608 | 1584 | 76 | 72 | 0 | 4 | 1584 | 1776234888 | 189275 | 9859 | 9384.4 |
| quoted-printable-uneven | 4096 | 4608 | 1584 | 8 | 4 | 0 | 4 | 1584 | 1796388409 | 170690 | 5480 | 10524.3 |
