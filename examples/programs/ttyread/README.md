# TTY Read

Replay invented inputs passed as individual arguments. No terminal, command execution, stdin or file access. Run from the repository root with a prebuilt compiler beside its library and rustc on PATH.

```sh
p=examples/programs/ttyread
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine interpreter --grant args --grant out -- "$(cat "$p/fixtures/decode.in")"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
rustc --edition=2021 "$p/witness.rs" -o target/ttyread-rust
target/ttyread-rust "$(cat "$p/fixtures/decode.in")"
```

Each argument holds one UTF-8 script with ASCII whitespace between fields. The grammar uses decimal numbers without signs.

```text
decode PROFILE... start NAME COMMAND...
PROFILE = line NAME MAP | byte NAME MAP MIN TIMEOUT
MAP = cr | keep
COMMAND = TICK read SIZE | TICK byte VALUE | TICK advance | TICK select NAME | TICK back
```

Use 1–16 unique names of 1–24 ASCII letters, digits or underscores. Ticks never decrease. Commands at a tick keep file order. Tick and timeout are at most 1,000,000, hence deadlines fit in 2,000,000. A script allows 512 commands, bounding buffered bytes and records by the same count. MIN is 0–512, SIZE 1–512 and VALUE 0–255. The decoder prints normalized commands with one-based numbers. Errors give the one-based token and cause, with token zero for frame errors. A dot on its own line ends each response. Limit each argument to 8,192 bytes and each response to 8 MiB. Pass 1–1,024 arguments within host command-line limits. An invalid argument count produces one unframed error.

Use `trace` in place of decode for immediate byte mode (MIN and TIMEOUT both zero). Translation keep preserves bytes. Translation cr turns byte 13 into 10 before queuing. A read takes up to its size from the front and can return empty. Output gives the read command number, start tick, completion tick, reason and translated values as VALUE@COMMAND. Left lists remaining bytes.

In line mode 127 erases one byte, 21 clears the unfinished line, 10 closes it including the newline, and 4 closes it without adding data. Even an empty record completes exactly one read. A short read leaves the suffix first. Records gives the remaining lengths in left, including zeros. Edit gives the unfinished line. A second read reports busy until the first finishes.

A positive byte minimum is capped by the request size. Once this many bytes are ready, the read takes everything that fits. With timeout zero it waits indefinitely. Editing controls have no special meaning in byte mode. The last wait row gives request number, start, size and condition. End of script never completes a read.

A positive timeout with zero minimum waits for the first byte, arming at the read tick. With both positive it starts at the first byte (at read start if prequeued) and restarts at every subsequent arrival until the threshold is reached. Expiry takes available bytes at the deadline, before commands at that tick. A pending timer is shown as by TICK.

Run `python3 -B examples/programs/ttyread/mutation.py interpreter` and again with native to check the restart rule against a temporary version that never restarts. For arrivals at ticks 1, 3 and 5 with a timeout of 3, restarting returns ABC at 5. The mutant returns AB at 4 and leaves C. With C at tick 3 both return ABC at 3.

Use explain for a final row per input byte, ordered by origin. The last column identifies the request which returned a byte or the command that erased it. A newline is data, even when translated from 13. The control category covers 4, 21 and 127 in line mode. Queued includes the unfinished edit.

The check compiles the same decoder with Rust and runs a separate Rust event loop with its own queue of records and timer. An additional test entry grid.vva needs only out. It generates 625 six-command scripts per profile, in base-five order. Python undoes erases backwards inside terminated segments and compares the third arrival with the first gap of at least two ticks. Both paths compare every response including leftovers.

Select sets a profile by name. Back exchanges the current and previous settings. Either requires no pending read, queued data, records (even empty ones) or unfinished line, checked after expiry. Back also requires a previous profile. A refusal preserves both settings. Switch rows include command number and both names. The catalog stays at the owner. Each worker needs only the indices and scalar rules. Audit borrows the names while reporting, so it never clones catalog strings.

Use compare with two names after start. It prints the first command number where read results (including origins, times and reasons), pending conditions or refusals differ. A difference confined to the queued or edited bytes is visible in the final audit but does not count until it affects a read or refusal. Both full histories follow, including the pending read after every command that leaves one waiting.

Replace compare with batch CUT to run exactly CUT commands, then an empty round, then the rest. CUT counts commands, including refusals and equal-tick commands. It can be zero or the script length. Each slot gets its own saved state and events. The owner checks run, batch, slot, command range and reply length before advancing either history. A reply includes changes to byte dispositions and the pending condition even when no read completes. Every advance reaches both slots.

Use resume CUT with the same two names and commands as batch, followed by retry and the replacement suffix. Supply as many new commands as the original suffix, with ticks no earlier than the last saved command. Run 1 executes the original. Run 2 restores the earlier terminal states, truncates the appended steps, and reuses command numbers under a fresh run ID. The owner injects old-batch, abandoned-run, missing and duplicate replies. It checks each resulting pair against fresh serial replay. IDs are local to this scenario. The reply checks detect protocol mistakes among these workers, with no claim to authenticate foreign data.

## Timing replay

Run `python3 -B examples/programs/ttyread/speed.py --size 96` for four scripts. The size is a multiple of six in 6–510. The driver checks all cut observations against Python before printing times. There is one elapsed sample per row, so compare orders of magnitude. The table gives nanoseconds and the interpreter/native ratio. The Rust timing entry compiles the same kernel at -O. The separate Rust event loop remains the witness for functional tests.

The measurement entry takes 1–16 scripts and needs clock in addition to args and out.

```sh
"$VALVALIA_COMPILER" run "$p/measure.vva" --no-store --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine native --grant args --grant out --grant clock -- "$(cat "$p/fixtures/restart.in")"
rustc --edition=2021 -O "$p/measure.rs" -o target/ttyread-measure
target/ttyread-measure "$(cat "$p/fixtures/restart.in")"
```

For each successive nonempty prefix, replay reconstructs the terminal from scratch. Carry keeps it and executes only the new command. Both keep one observation per cut. Timing includes terminal setup, command dispatch, allocation and construction of observations. It excludes compilation, parsing, formatting, output and final destruction of observations.

* Inspected counts executions of commands, including reconstructed ones.
* Retained sums unread and unfinished bytes at published cuts. It excludes history, consumed prefixes, metadata and allocator capacity.
* Timer changes count executions that change the observable deadline, including arming and cancellation.
* Reply bytes count bytes returned by reads, including reconstructed ones.

The header contains variant, those four counters and elapsed nanoseconds. Per-cut rows contain command number, unread bytes, unfinished bytes, complete record count, pending request number and deadline (zero for absent), then any completed reads. The speed check uses edit, one-byte reads, sparse typing and idle advances.

## Compiler checks

The stage 12 check runs the working twin of each file in refusals, then requires the corresponding diagnostic, location and reason. The cases return a view into a local catalog, clear a catalog under an audit, borrow one setting twice in a swap, reuse a moved queue, join twice and move Stdout to a worker. The stream check expects the transfer diagnostic inside the pinned task library. Its passing twin sends bytes back to the owner for output. Rust compiles and runs the first five twins and rejects all five mistakes, using a scoped JoinHandle for the fifth. Rust has no matching valvalia stream grant.
