# Serial search timings

Local Linux x86-64, AMD Ryzen 9 9955HX, valvalia 68b1964e6. Median of three
serial runs per row after one warm-up, including creation of search state
and rendering each returned plan, excluding compilation, input parsing,
final report and I/O. Rust uses `-O` and the same jobs and visit budgets.
The Rust column uses the trials run alongside native. Shared host and short
timings make these observations unsuitable for a speed threshold.

| Job | Policy | Interpreter ms | Native µs | Rust µs | Interpreter / native |
| --- | --- | ---: | ---: | ---: | ---: |
| repeat | plain | 131.964 | 14.296 | 6.412 | 9,231× |
| repeat | saved | 72.504 | 9.137 | 6.692 | 7,935× |
| repeat | keep | 147.963 | 22.672 | 9.969 | 6,526× |
| repeat | restart | 409.700 | 49.432 | 23.033 | 8,288× |
| near | plain | 5.311 | 1.032 | 0.401 | 5,146× |
| near | saved | 7.628 | 1.032 | 0.370 | 7,391× |
| near | keep | 5.689 | 1.032 | 0.360 | 5,512× |
| near | restart | 5.538 | 1.132 | 0.631 | 4,892× |
| impossible | plain | 48.046 | 6.171 | 2.785 | 7,786× |
| impossible | saved | 31.926 | 4.588 | 3.757 | 6,959× |
| impossible | keep | 49.658 | 6.222 | 3.136 | 7,981× |
| impossible | restart | 64.781 | 9.618 | 4.378 | 6,735× |

[Inputs](speed.txt) · [Visit, completion, reuse, reply and byte counts](speed.out)

Restarting the repeated-length job was slowest on both engines. It visited
300 positions to return the same 15 plan payloads (255 bytes) as the retained
90-visit walk. Sharing finished suffixes in a single pass brought 90 visits
down to 42, with 20 hits. The exact-fit job has no reuse and the extra
lookup can cost time. The impossible final piece produced no plan bytes.

The earlier bucket loop iterated over all eight array entries by value.
[The measurement driver](measure.py) restores that loop in a scratch copy.
Switching to indexed reads of the actual bars lowered saved-search times
on repeated lengths from 172.475 to 72.504 ms interpreted and from 20.919
to 9.137 µs native. On impossible input they went from 99.290 to 31.926 ms
and 12.413 to 4.588 µs. The reduced [eight-element loop](tests/bucket.vva)
retains all eight entries. Both loops returned 128115 over 1,000 keys.
A single run went from 1,266.958 to 218.423 ms interpreted and from 250.880
to 13.455 µs native. These paired observations also include measurement noise.
