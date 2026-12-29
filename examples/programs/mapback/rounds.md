# What survives a round

[The owner](catalog.vva) keeps the current build and one entry for each
superseded build with outstanding tickets. The serial control and
[scoped calls](parallel.vva) use the same [decoder](chunks.vva) and
[frame groups](delivery.vva). They return owned batches. A slot is an index
in the owner's vector. It has no dependency on OS thread identity.

For example, a decoder can receive just the continuation digit of a column,
then no bytes, then its final digit. The multiplier and accumulated bits
remain in the slot across both calls. A subsequent comma closes the segment.
Exhausting this chunk leaves the decoder active. The separate end step
finishes any last segment and checks the line count. The owner collects
the completed rows before building either index. One bad slot discards the
whole staged installation.

For frames, a bundle index modulo the slot count selects a group. Unknown
bundles go to slot zero. Each reply carries the trace and build, base frame,
slot and numbered answers. The owner verifies all of them, including a
reply from each empty slot, then reorders the answers. A delayed delivery
also carries a sequence. A rejected round leaves the previous frame cursor
intact and retains each group's attempt count. The next call may use a
different width. All workers have joined before the last pin can be released.
The queue owns text and logical IDs, so it can discard a late reply even
after the old map has gone away.

## Evidence

The [driver](threads.py) compares 146 replies and errors in serial and at
each grant on both engines. It checks the two pairs of calls in the emitted
`spawn` specializations and the two pairs in the slice visitors, by the
type of the worker. The thread fixtures reach four finished segments in a
single decoder batch. The repeated Linux sample reaches two per chunk.
The delayed two-frame fixture reports both answers in one group.

| Logical decoder slots | Grant | Peak Linux tasks | Checked repetitions |
|---:|---:|---:|---:|
| 4 | 1 | 1 | 96 |
| 4 | 2 | 3 | 96 |
| 4 | 4 | 5 | 96 |

The sample polls `/proc/PID/task` including the main thread. Sampling can
span starts and exits. These observations do not count simultaneous work.
All four jobs had 32 markers each. See [commands](README.md#measurements-and-checks).

## Other delivery rules

These are design comparisons. This version uses only scoped calls and
parallel slice visitors.

* A phase could collect each slot's completed segments or numbered frame
  answers in send order, grouping slots by input order. Frame numbers must
  still restore trace order across groups.
* A pool could retain digit state, partially read fields, offsets, deltas,
  frame routing buffers and attempt counts. Rejecting an old pool reply
  would leave the worker changes in place. The application must still check
  that the ticket is pending and names the intended build. An owner would
  shut down each pool exactly once.
* A stream sending one segment per step would interleave producers in
  step order and bound pending delivery to one segment per live slot.
  The receiver would still retain all rows needed for the map. A producer
  with partial input would need an explicit progress message. Returning
  `None` would retire it for the rest of that stream.
