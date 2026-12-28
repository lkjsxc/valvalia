# Case Cut

From the repository root set VALVALIA_COMPILER to an absolute path with its
library beside it. The check requires Python 3 and rustc. It emits fresh
valvalia IR in target/ and checks exact transcripts.

```sh
python3 -B examples/programs/casecut/check.py interpreter --through 13
python3 -B examples/programs/casecut/check.py native --through 13
"$VALVALIA_COMPILER" run examples/programs/casecut/main.vva --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant input --grant out < examples/programs/casecut/fixtures/probe.txt
```

One frame per LF, printable ASCII, exactly one space between fields. Send
`probe ID HEX`. Answer `ask ID 0 0 HEX` with `say ID 0 0 VERDICT`. Only
`fail X` (any single uppercase letter) starts a reduction. Both `pass` and
`invalid` skip it. This command stops after the initial verdict. Integers
are unsigned decimal with at most nine digits and no leading zero. Bytes
are lowercase hex or `-` for empty, up to 4096 bytes. Maximum input frame
8448 bytes excluding LF. An error ends the session. EOF is clean only
between commands. No command execution, file access or ambient authority.

`builtin ID HEX` probes locally. The rule returns X when A precedes C,
otherwise Y if B occurs, otherwise pass. The pipe driver in check.py tests
one ASCII CSV row with comma separators, double quotes around whole fields
and doubled embedded quotes. It disallows CR and LF. A malformed row is
invalid. A difference from naive splitting in field count gives failure F.

`cuts line|byte G HEX` lists each omitted half-open byte range, remaining
hex and zero-based input offsets. G ranges from 1 to the number of units.
The ith boundary is floor(i × units / G). LF ends a line and stays attached,
including after CR. A final unterminated fragment is a line.

`run ID local|pipe line|byte HEX` asks for the original at round and
trial zero. Further trials and rounds start at one. Each reply is echoed.
Begin at min(2,n) parts, commit the first matching failure code and restart.
After a miss double G up to n, stopping on a miss at n or empty input.
The cut record gives ID, round, trial, unit, G, current half-open byte
range and verdict. The done record gives ID, final hex and original offsets.

`both` in the unit field runs lines then bytes on the confirmed survivors.
A completed byte pass rules out any single deletion retaining this code
with a deterministic driver. It gives no guarantee of global minimum size.

`duo ID DRIVER MODE HEX ID2 HEX2` alternates cases by query. The generic
judge suspends on a reference to two slices in the caller. The driver must
answer the pending ID, round and trial. Only after resume consumes the
continuation can the owner replace the file.

`batch ID DRIVER MODE HEX [ID2 HEX2]` sends every trial at one granularity.
Drain each active case through `end ID ROUND COUNT` before writing replies.
Return exactly COUNT answers per case, in any order across both. The owner
checks them all before either case moves and takes the lowest winning trial
number. It echoes replies in trial order. Invalid keys abort the session.

`unique` takes the same fields as `batch`. Within each batch only the
first trial of each distinct byte string is sent. Its answer covers all
equal candidates, even with a different cut boundary. No cross-case or
cross-round reuse. Both commands close with `stats ID TRIALS QUERIES
COMMITS COPIED`. Counts include the original. COPIED counts survivor
bytes written into replacements. Trials borrow slices, hence copy zero
payload bytes. Hex encoding, initial decoding, origin indices and runtime
allocation traffic are separate from these payload copies.

`limit N ID DRIVER MODE HEX [ID2 HEX2]` uses distinct queries and grants
each case N queries including its original. N must be positive. A batch
that does not fit is never issued. `unfinished ID VERDICT HEX OFFSETS`
reports the last confirmed failure and makes no minimality claim. Missing
answers abort. Treat output as incomplete after a write trap or process
failure, even if an earlier request or decision was visible.

## Replay and independent verification

Save the command and stdout of run, duo, audit, batch, unique or limit. Prefix its
command with `replay ` and feed the saved output immediately after it.
For example, from the repository root use the same run command as above
with stdin redirected from examples/programs/casecut/fixtures/replay.txt.
The program regenerates every request, end marker, decision, result and
count. It checks local verdicts too. Pipe verdicts supply the evidence for
the decisions. Replay certifies consistency only. A mismatch reports its
one-based record number. Malformed frames and missing records use protocol
errors. Saved result frames with offsets may span 32768 bytes. The next
line after a complete transcript starts another command.

For a fresh check use `audit ID CODE HEX` with the external driver. The
program checks the final failure again and, if it matches, asks separately
about every single deletion. It reports lost, minimal, or each removable
index and a redundant count. Only a completed audit supports the claim.

## Compact local runs

`compact batch|unique ID MODE HEX` omits request and verdict frames.
It keeps every cut, miss, result and count. It cannot be replayed. Batch
judgments use an index of A, B and C positions. The earliest surviving A
must precede the last surviving C for X. The ordinary serial rule scans
two slices and also checks local replay independently of this index.

The speed check times a ready process over pipes, including hex input,
both passes and compact output, after a warm-up probe. It compares each
complete decision stream with the Python oracle. Each workload contains
64 lines of 16 bytes including LF. A starts the first line and C ends
the last before LF. Filler is x or a zero-padded decimal line number.
Rust uses a direct loop and materializes its equality keys. Its timing
includes those allocations. The interpreter runs once per variant,
native ten times and Rust thirty times. Results are arithmetic means.
Ratios include pipe overhead. They do not measure compiler startup.

The six pairs in fixtures/ownership exercise replacement during a loan,
return of a local view, growth with a live borrowed set key, repeated
resume, repeated send and capture of Stdin by a worker. The capture keeps
the closure callable through Fn so the paired-call authority check is
reached. The positive twin observes Stdin at the owner. Rust checks the
four shared forms directly. Suspended turns and the Threads capability
are specific to valvalia.

## Four logical workers

Prefix a batch, unique or limit command with `workers forward` or
`workers reverse`. For example, from the repository root run

```sh
printf 'workers forward batch 1 local both 41424243\n' |
  "$VALVALIA_COMPILER" run examples/programs/casecut/main.vva --no-store \
    --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
    --grant input --grant out --grant threads=4
```

Threads is optional. The ordinary checks use the default width of one
except for explicit parallel fixtures. The worker check uses 1, 2 and 4
on both engines. Each grant caps scheduling. The interpreter may execute
all work sequentially. The native test builds the same IR and samples
the Linux Threads field of /proc/PID/status at 0.3 ms intervals during
128 repetitions. The harness prints pairs of observed thread counts and
sample frequencies. These samples include the owner and can miss short
threads or count threads exiting after a join. They do not count
simultaneous trial evaluations.

The owner assigns the issued requests cyclically to positions 0–3 or
3–0. A position owns a reusable list of request numbers and a private
outbox. Each local phase shares one file across all four positions. Each
pipe phase reads the complete set of answers at the owner, then the
workers decode the frames. No capability reaches a parallel arm. The
owner takes the four owned messages in position order after the join.
It checks the generation, worker, request numbers and complete coverage,
then checks each external case, round and trial separately. For example,
a frame for case 9 in a batch for case 7 comes from the current read.
Even a correctly dated worker message carrying that frame is rejected.

The ordinary transcript is followed by four
`worker INDEX JOINS ITEMS IDLE REUSES PEAK` lines and
`joined JOINS ITEMS`. REUSES counts transitions from an empty assignment
to a nonempty one. PEAK is the largest assignment to that position.
Shutdown checks totals against the charged requests. Replay only the
ordinary transcript, omitting this scheduling report and the workers
prefix. A future scoped pool could own the reusable states, generation
and message drain inside Team.request. External identities would still
need checking at the reducer.

Input frames for commands with two cases share the 8448-byte limit.
Reply frames allow up to 41 bytes before LF. The owner may buffer
at most one batch of replies per active case. The protocol bounds stored
input and each batch, without promising a total run time or output size.
Use a query limit for a costly driver. The harness uses deadlines and
never treats a timeout or a broken stream as a negative verdict.
