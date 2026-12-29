# Revision Hunt

Find the first bad change on a supplied revision graph. Exactly one revision
introduced the failure. Every descendant fails, even when only one parent
carries the failure. The root passes and the tip fails. The tool reads a
script from standard input. It never opens a repository or executes a test.

## Run

Start at the repository root. Set `VALVALIA_COMPILER` to the absolute path
of the binary beside its `library/` directory. These commands use the
`68b1964e6` compiler and library surface.

```sh
p=examples/programs/revhunt
v=$VALVALIA_COMPILER
printf '%s\n' 'R A:R B:A T:B|skip A;fail B;causes;plan 2' |
  "$v" run "$p/main.vva" --no-store --library-dir "${v%/*}/library" \
    --engine interpreter --grant input --grant out --grant threads=1
printf '%s\n' 'R A:R B:R C:R D:R,B,C T:R,A,B,C,D|mode 2 last;plan 2;issue 2;reply 1 2 D fail;outlook 1' |
  "$v" run "$p/main.vva" --no-store --library-dir "${v%/*}/library" \
    --engine native --grant input --grant out --grant threads=2
```

The first script returns the following line.

```text
ok 1 / ok 2 / causes A>B>T B>T / ambiguous A B tests A=closed B=closed
```

A skip at A leaves it a possible cause. Replacing that skip with a pass
would exclude A and identify B.

## Input and bounds

One UTF-8 request per line, with a pipe between graph and script.
Separate revisions with ASCII whitespace. Write the root as `NAME` and
each other revision as `NAME:PARENT,PARENT`. Parent names are unique within
a list and must already exist. Only the final tip can have no child. Names
are unique and use 1–24 ASCII letters, digits, underscores, hyphens or dots.
Revision IDs start at zero in input order. Separate commands with semicolons.
Answers appear in the same order, separated by ` / `.

The entire batch is limited to 1 MiB and 2,048 requests. A request allows
16 KiB of input, 96 commands and 256 KiB of response text. A graph has
2–32 revisions and at most 12 parents per revision. That bounds a run to
30 accepted answers. A scan compares at most 30 singles and 435 pairs
over at most 31 possible causes. An outlook considers at most nine branches.

Batch errors begin with `error 0`. Graph errors carry a zero-based position.
Script syntax errors carry a one-based command number. An output or command
overflow replaces the line's answer. A rejected test report leaves evidence
and tickets unchanged. The next line always starts an independent session.

## Evidence and advice

- `graph` lists IDs, names and parents. `causes` gives a path to the tip
  for each possibility in ID order. Walking back, choose the lowest parent
  ID that the cause could reach.
- `pass NAME`, `fail NAME` and `skip NAME` close an untested interior test.
  A pass excludes its inclusive ancestors. A failure keeps just those
  ancestors. A skip keeps every possibility. All three advance the version.
- `state` prints run, version, live causes and accepted reports with the
  causes first excluded by each. `why NAME` shows the first contradicting
  answer with a path or ancestor set. For a survivor it shows the predictions
  for all reports, marking skips.
- `singles` gives every available test with both outcomes possible, even
  when the test itself has been excluded as a cause. `rank` orders all
  useful singles and pairs. Entries give worst group size, sum of squared
  sizes and cause lists in pass/fail order. The four pair groups are PP, PF,
  FP and FF. Empty groups stay visible. Scores exclude skips.
- `plan B` accepts budget 1 or 2. Minimize worst size, then sum of squares,
  then test count, then ID list. The answer includes the runner-up when
  present and the successive winners in scan order, singles before pairs.
  A terminal answer names the sole cause or gives every unresolved cause
  and the reason each test cannot separate them.
- `compare A B` scores two distinct useful tests against the best set.
  Each `then X>Y` gives the sizes of Y's pass and fail groups after X
  passes, fails or is skipped. A star means Y would still narrow the search.
  In [the four-interior example](fixtures/counterexample.txt), D and A
  lead the single scores, but together can leave three causes. B and D
  leave at most two.

## Pending work

`issue B` opens one ticket per chosen test. `pending` lists `RUN.TICKET=NAME`.
Use `reply RUN TICKET NAME OUTCOME` with 1–9 decimal digits per numeric
field and a pass, fail or skip. Return the tickets in either order. A match
can still supply evidence after its partner reports. An incompatible or
misaddressed reply leaves the ticket open. While any remain, advice is
provisional and new issues and manual reports are refused.

`outlook B` projects follow-up advice for each set of pending outcomes
in ticket order, including skips and contradictions. It consumes no tickets.
`restart` increments the run, cancels outstanding work, clears the saved
groups and resets the ticket serial to one. The graph and scheduling mode
survive. Delayed results from an old run fail even for the same test.

`play B first TAPE` runs an isolated serial search with one letter per
interior revision in ID order (`p`, `f`, `s`). Use `last` to reverse the reply
order. Each step shows live causes in brackets, the winner and the answer
used. A question mark marks provisional advice.

## Scoring workers

The initial planner uses a fresh serial scan. `mode S serial` enables
retained scoring for plans and issues with 1–4 logical slots. `mode S first`
and `mode S last` use scoped calls and inspect proposals in forward or reverse
order after the join. Two slots use `std::task::update`. Other widths use
`std::slice::par_for_each` on distinct records. Only the owner performs I/O.

`round S B` uses an explicit slot count and budget with the current ordering.
Number every interior single and then every pair in ID order, including
closed tests when assigning positions. A slot owns positions modulo S.
A compatible round intersects saved masks with the live causes and retires
closed or constant tests. Each slot reports the number examined and its
two best size vectors when present. The owner checks run, evidence version,
layout, unique slots, work counts, every group and both leaders against a
fresh scan before installing the complete batch. `audit` dumps the saved
masks by slot, with bit i for cause i.

`hold S B` computes one batch and delays installation. `deliver ok` consumes
that batch and checks it against current evidence. An accepted answer or
restart makes it stale even if the winning IDs stay the same. To exercise
rejection, replace `ok` with `missing`, `slot`, `duplicate`, `version`, `count`,
`visits`, `group` or `size`. This damages only the last delivery. Retry with
`round` to use the last accepted groups.

The pinned library has no phase, pool or stream calls. A phase could collect
cell updates followed by a tagged leader report per producer in input order,
preserving each producer's send order. A pool could retain accepted masks
by slot, stage proposed changes separately and shut down once. Rejecting
a stale reply cannot undo a worker write. In a stream even an empty slot
would send its report because `None` retires a producer. The program must
still check group membership against graph ancestry and current evidence.

## Reproduce the checks

Use Python 3, rustc (tested with 1.97.0) and Linux with `/proc` for the native
thread sample. Run one command at a time. Scratch files under
`target/revhunt` include generated input, expected transcripts and results.

```sh
p=examples/programs/revhunt
mkdir -p target/revhunt
rustc --edition=2021 -O "$p/witness.rs" -o target/revhunt/witness
printf '%s\n' 'R A:R B:A T:B|skip A;fail B;causes;plan 2' | target/revhunt/witness
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
```

Use `--part core` for transcripts and the skip-as-pass mutation. This splits
into `scripts` and `searches` for short runs. Python plants a cause and
propagates the failure through children. Rust walks parents and uses scoped
threads for parallel scoring. The eight three-interior graphs cover every
nonroot cause, skip subset and budget, with reverse runs for pairs. The
oracle compares each prefix. The mutation must change only the skip case
in the paired [skip](fixtures/skip.txt) and [pass](fixtures/pass.txt) controls.

Other parts are `bounds`, `ownership`, `threads` and `speed`. The bounds check
splits into `batch` for the byte limit and `records` for other limits. Ownership checks
six expected errors at their source sites and runs their passing twins
with both compilers. Rust uses a scoped adapter for the two task examples.
The thread check looks for both paired sites in fresh IR and compares
whole scripts for grants 1, 2 and 4. Use `threads-1`, `threads-2` or
`threads-4` individually. Sampling the native child's task directory can
span thread starts and exits. The observed peak is a separate measurement
from grant and slot count.

`cost` reports fresh cause placements, scores, saved mask bytes and modeled
reply bytes. A saved cell has four 64-bit masks. A reply has eight 64-bit
header words, six per cell and nine per leader. These counts exclude
allocator overhead. The speed entry uses input, out and clock grants. It
times worker scoring and local leaders over four serial rounds with two
tests allowed, starting empty and then applying pass A, pass B and skip C.
Checks compare the outputs before reporting median totals over three runs
per shape and variant. Timings exclude compilation, I/O and validation.
Rust retains explicit groups. Visits exclude pruning and eligibility checks.

## Language probes

[Small probes](probes/) preserve valid Rust forms refused by the pin.
Borrowed partition hits the positional lifetime limit. Explicit pushes
keep both groups borrowed. The qualified Ord comparator fails, so the
program sorts with `Score::cmp`. The captured borrowed enum swap fails and
direct assignment to a captured owned option also fails. Swapping owned
scores inside the closure and then borrowing names from history keeps
the names valid after the score list is gone. Automatic error conversion
through `?` requires nominal or scalar heads here. The parser uses a nominal
ticket-number error. The static string examples include direct matching
as a passing alternative to mapping the error.

```sh
p=examples/programs/revhunt
v=$VALVALIA_COMPILER
"$v" run "$p/probes/choice_ok.vva" --no-store --library-dir "${v%/*}/library" --engine interpreter
rustc --edition=2021 -Awarnings "$p/probes/choice.vva" -o target/revhunt/choice
target/revhunt/choice
```
