# Replay Clip storage and conversion measurements

The serial measurements are from stage 11, before the stage 13 worker
assignment and diagnostic options. The benchmark uses the same input
workloads on the current program.

Measured on devmain with idle CPU and I/O priority. Times are median milliseconds
over three complete process launches per case. The Rust comparator and native
binaries were built once per run. The interpreter loads fresh checked IR on
each invocation. These runs shared a busy host. Small native times and ratios
include scheduler and process startup noise.

| Capture | Layout | Interpreter before | Native before | Rust before | Interpreter after | Native after | Rust after | After interpreter / native |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| overlap | shared | 7381.015 | 0.897 | 0.869 | 3954.610 | 0.993 | 1.038 | 3982 |
| overlap | copy | 7098.282 | 1.038 | 0.764 | 4203.847 | 1.514 | 0.772 | 2777 |
| disjoint | shared | 7206.911 | 0.960 | 0.977 | 3977.171 | 0.415 | 0.744 | 9584 |
| disjoint | copy | 7099.861 | 1.032 | 0.977 | 3971.104 | 0.455 | 1.746 | 8728 |

Before optimization the parser scanned frame text as a command, checked ASCII
separately and branched on every hex digit. Output appended two Unicode
characters per pixel. The new parser checks LF and ASCII together, looks for
a command in a bounded prefix and uses a decode table. Output fills an
exactly sized byte vector before UTF-8 validation.

The [reduced output loop](fixtures/hex-loop.vva) times the two hex writers.

- interpreter took 1545.516 ms with characters and 1515.063 ms with bytes.
- native took 0.791 ms with characters and 0.233 ms with bytes.

For 48 accepted packets in each case, the two codec writes copied 18,432 bytes.
The queue layout copied another 9,216 bytes and peaked at 10,752 retained bytes.
The shared store copied zero extra pixel bytes and peaked at 3,840 bytes for
overlap and 9,216 for disjoint clips. All runs used 21 steps including 13 to
drain, with peak histories of 1,536 bytes and peak packets of 768 bytes.

See the [storage experiment](README.md#storage-experiment) to rerun the workloads.

## Worker samples

In stage 13 each native executable processed 96 captures. Four exporters
read the same sequence of eight frames per capture, with 64 pixels per
frame. The harness sampled Linux thread
counts for that executable, including the main thread, and verified the
complete output independently. A number in the table counts observations.

| Grant | 1 thread | 2 threads | 3 threads | 4 threads |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 54 | 0 | 0 | 0 |
| 2 | 92 | 11 | 0 | 0 |
| 4 | 96 | 45 | 16 | 11 |

At each grant, [the joined checks](joined.py) compared 12 schedules
including forward, reversed and serial assignment on each engine. The
[rounds fixture](fixtures/13-rounds.out) ended after ten steps including
three to drain. It accepted 12 packets and discarded one after the join.
Five clips completed and two were cancelled.
