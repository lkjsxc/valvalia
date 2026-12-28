# Wake Ring

A single-threaded executor with a virtual clock and a text simulation of a
rate-limited request server. There is no network access or wall clock in the
program. Each new task goes to the tail of the ready queue. A pending poll
yields its place and must arrange another wake. Each ID occupies at most one
ready slot, even if signalled during its own poll. IDs live for one run and
are never recycled.

## Run

From the repository root, set `VALVALIA_COMPILER` to the compiler executable.
The file grant should name only this program directory. The executable reads
one scenario and writes the log to standard output.

```sh
D=examples/programs/wakering
"$VALVALIA_COMPILER" run "$D/main.vva" --no-store --engine native \
  --grant args --grant out --grant files="$D" -- service busy.txt
python3 -B "$D/check.py" interpreter --through 12
python3 -B "$D/check.py" native --through 12
```

## Scenario

Use UTF-8, one setting per line in this order. Separate key and positive
decimal integer with ASCII spaces. One virtual tick is the unit of time.

| Setting | Meaning | Maximum |
|---|---|---:|
| clients | Number of independent callers | 2000 |
| queue | Buffered requests, excluding the one in service | 1024 |
| batch | Clients arriving together, beginning at zero | 2000 |
| spacing | Ticks between batches | 10000 |
| burst | Initial and maximum tokens | 1000 |
| refill | Ticks per new token, counted from time zero | 10000 |
| cost | Ticks of work per request | 10000 |
| timeout | Ticks from submission, including blocked time | 100000 |
| attempts | Total tries per caller | 8 |
| backoff | Delay multiplier after attempt k, in ticks per k | 10000 |

[Small example](tiny.txt) and [500 clients](busy.txt). The server takes the
oldest queued request, then waits for a token. It skips expired work before
taking a token. A reply at the deadline is late. The next attempt has a
distinct ID even if the old request is still queued. After the last client
finishes the server drains the backlog and stops. Files and logs live in
memory. The indexed heap needs one ticket per alarm armed during a run.

Every traffic line is `tick task event value`. Server ID is zero, client IDs
start at one, and a request number is `client * attempts + attempt - 1`.
The events `call`, `blocked`, `queued`, `take`, `stale`, `work`, `late`,
`reply` and `ok` carry a request number. `throttle` names the refill tick,
`timeout` and `failed` give the attempt, and `stop` counts finished work
including late work. The following `task result value` lines report server
work and each client's successful attempt or zero for failure. The last
line is `summary successes failures queue_peak final_tick`.

## Execution rules

* Virtual time advances only when the ready queue empties. The binary heap
  orders equal deadlines by creation ticket. The clock enqueues the entire
  due group before another poll. A sender retains its word when blocked.
  The head waiter keeps its place through notification and repoll.
* Selection polls arms left to right and withdraws losing interests.
  Dropping a join interest leaves the child running. A completed task's
  result remains available to the report. A join mailbox transfers its
  typed payload once.
* Cancellation marks a subtree and merges the per-owner resource stacks
  by acquisition order. A callback consumes its captures before any new
  cancellation it requests is processed. The executor removes cancelled
  timer and channel registrations. The test executor expects every task to
  settle and asserts on a stalled run.
* Typed tasks implement `Task<Context>` with an associated output. A
  monomorphic `Runnable` slot bridges the heterogeneous boxed queue because
  this compiler rejects an object with a generic trait. Borrowing tasks run
  in a scoped collection. The [manual](manual.vva) and [straight-line](straight.vva)
  versions of echo, pulse and measure share the clock and compare exact
  logs. `suspend` saves a continuation at each operation call. A driver
  still has to register the wake and resume it. An input borrow and an
  owned string both survive a pause. Keeping a view of a local string over
  the pause gives E_BORROW. Reborrow it after the reply.

## Checks and timings

`check.py` writes scratch files only below `target/wakering`. It needs
Python 3 and rustc with edition 2021 support. The Rust witness compiles the
shared task and executor modules as Rust, with a Rust entry point and the
manual version for suspended functions. This checks two toolchains on the
same algorithms. Python independently predicts timer, channel and traffic
logs, including the result lines, using ordered events. The other cases
have fixed expected text. No timestamps from the host enter these logs.

The numeric mode runs the built-in demonstrations through stage nine.
The check driver adds the service fixtures at ten and load checks at eleven.
Stage twelve runs the five [ownership pairs](ownership) through both compilers.
Each refusal must match the expected code and valvalia location. The twins
execute with no grants. These pairs check borrowed wakers and consuming
join handles. The runtime uses shared IDs and one-shot mailboxes instead,
so stale notifications also need the executor checks.
Append `--full` for a million periodic timers and 200,000 messages on 10,000
tasks. The reduced cases compare both schedulers over 100 tasks for ten
turns. Each case checks an independent sum of delivered values. Times cover
a fresh process, including reading and checking fresh IR in the interpreter.
Native and Rust compilation are excluded. Full ordinary heap and link runs
are timed on native only. The specialized periodic queue requires equal
periods and no external cancellation. The specialized ring requires a
synchronized round on each single-word link.

For a negative control run either check command with `--through 6 --mutant`.
It must fail with `poll-completed` after the timed-out reader is notified by
a later arrival. The change removes only the receive withdrawal in a
scratch copy. The unchanged fixture expects the later reader to get 73.
