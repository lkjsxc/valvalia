# Kana Convert

This converter reads scripted UTF-8 records. It uses only the dictionary in
each record. IDs count from zero in file order, so two identical entries are
still two choices. The converter compares Unicode scalar values exactly.
It does no normalization, segmentation by grapheme or external lookup.

## Run

From the repository root set `VALVALIA_COMPILER` to the absolute path of
the valvalia executable with its matching library beside it.

```sh
mkdir -p target
p=examples/programs/kanaconvert
v="$VALVALIA_COMPILER"
"$v" run "$p/main.vva" --no-store --library-dir "${v%/*}/library" \
    --engine interpreter --grant input --grant out < "$p/fixtures/kami.tsv"
rustc --edition=2021 -O "$p/model.rs" -o target/kana-model
target/kana-model < "$p/fixtures/kami.tsv"
for engine in interpreter native; do
    python3 -B "$p/check.py" "$engine" --through 13
    python3 -B "$p/wrong.py" "$engine"
    python3 -B "$p/speed.py" "$engine"
done
for grant in 1 2 4; do
    python3 -B "$p/sample.py" "$grant"
done
```

The basic grants are Stdin for the script and Stdout for the answers.
Thread checks add `--grant threads=N` for N of 1, 2 and 4. The checker
writes input, expected output, Rust output and engine output under
`target/kanaconvert`. Run one check at a time. The mutation test works on a
scratch copy there. Python 3, rustc and the standard libraries suffice.
The full check can take several minutes. To run the same checks in
separate suites, set `engine=interpreter` or `engine=native` and run

```sh
python3 -B "$p/check.py" "$engine" --through 13 --suite product
python3 -B "$p/check.py" "$engine" --through 13 --suite ownership
for grant in 1 2 4; do
    python3 -B "$p/check.py" "$engine" --through 13 --suite workers --threads "$grant"
done
```

## One request per line

Fields are separated by tabs. LF ends a record and the final LF is optional.
Tabs and LF are reserved. Spaces and CR are ordinary field data. The fields
in order are mode, four transition costs (00, 01, 10, 11), dictionary size,
then four fields per entry (reading, spelling, class, base cost), then the
mode's arguments. Numbers are unsigned decimal. A class is 0 or 1.

| Mode | Arguments | Reply |
| --- | --- | --- |
| D | none | Four costs and every ID with class, base, reading and spelling |
| M | reading | All matches by start then ID, followed by `end` |
| P | reading | Best two paths by bounded full enumeration |
| A | reading | Best two paths from a fresh scan and path table |
| I | reading | Check the index against a scan, print hits by end and ID, then paths |
| V | one or more readings | Compare every prefix row for a paste and successive scalar appends, then print paths for each reading |
| B | slot count, command fields | Serial partitioned dictionary search |
| T | slot count, reverse flag, command fields | Same protocol using scoped searches |
| E | command fields | Incremental edits |
| F | command fields | Same edits with a fresh scan after each change |

A reply ends with a line containing a dot. A malformed record gives
`error KIND FIELD`, with fields counted from one and zero for a whole
record or batch. Invalid UTF-8 points to the first malformed field.
The `path` line gives total cost, choice count and text.
Each following `word` line gives ID, scalar start and end, byte start and
end, class, word cost, transition cost, reading and spelling. Both ranges
are zero-based and half open. In M there is no preceding word. Literal ID
is dictionary size plus the scalar position, in class zero at cost nine.
Empty input has one path with no choices.

## Editing

In E, F, B and T, each command is a field. Follow `+` with a text field and `-`
with a scalar count. Use `?` alone to read the current result. Each step
prints `state REVISION LENGTH VERSION` and the paths. Revisions start at zero and
advance even on a successful empty append or zero erase. Removing too many
scalars prints `reject erase` and keeps the old state.

Use `!` followed by a one-based rank and the displayed revision to
confirm. A stale revision or missing rank leaves the reading and counts
alone. On success, `commit` carries the owned text, `learn` lists one
spelling per changed ID in file order and the reading clears. `uses`
shows every count after each step. Each occurrence of an ID reduces its
future price by one down to zero. Literal choices never learn. Repeated
IDs keep gaining uses even at zero cost.

Use `~` while the reading is empty to undo the most recent confirmation.
The history stores the actual counts and reading. The editor restores both,
recomputes the paths and advances the revision. A nonempty reading gives
`reject busy`, and an empty history gives `reject history`.

The compiler on the tested revision rejects a loop over mutable entry
records that keeps borrowed row spellings across iterations. The separate
count vector lets one pass over IDs apply the deltas and return borrowed
spellings. The owner reads them immediately. Similarly, the field selector
uses a higher-ranked bound so the argument supplies the returned loan.

Each input position in the incremental editor has an immutable row. An
erase drops later rows, scalars and byte offsets together. To extend one
position, follow the new text backward in the trie, visiting each terminal
along the way. The index stores IDs, so the price can change without
rebuilding it. In I, a separate candidate list borrows names from a
longer-lived catalog. The catalog owns the strings, even after a list moves.

## Dictionary batches

B takes 1 to 4 slots and the same commands as E. Entry ID modulo the
width determines its permanent slot. A worker keeps its reverse index
and the last scalars up to its longest reading. An erase restores that
suffix from the owner's retained tape. A worker with no words keeps
an empty suffix.

Each accepted change emits one `batch SLOT REVISION VERSION PREFIX LIMIT SIZE` line per
slot with its new tail after a tab. Each `match END ID START PRICE`
line describes one of the SIZE dictionary hits. Endings satisfy
`PREFIX < END <= LIMIT`. Quiet slots send empty batches. Hits are sorted
by ending and ID. The owner merges those lists and adds literals.

The cost version starts at zero and increases on each confirmation
and undo, even if counts return to a previous value. Each proposal
contains only owned data. The owner checks that every expected slot
answered exactly once for this revision, version and range. It checks
the suffix and verifies all hits, including omissions, against an
independent direct scan. This extra scan is specific to checked batches.
Only then does it update the prefix table and replace slot state.

To exercise recovery in B or T, prefix a changing command with the fields
`X` and a fault name from `duplicate missing slot revision version range
tail price hit omission replay`. The owner changes a received proposal,
prints `reject batch REASON` and retries the unchanged request from the
same slot states. A duplicate needs two slots. Price, hit and omission
need a match. Replay substitutes slot zero's last full nonempty batch,
updating only its input revision. It needs the same range and a different
cost version. The replay test pastes a word after learning, erases it and
undoes the confirmation. The same word now has its old, higher price.

## Scheduling and ordering

T takes the same slot count as B, followed by 0 for ordinary delivery
or 1 to reverse the proposals after joining. Two slots use
`std::task::spawn` with one worker, one local search and one `join()`.
Other widths use `std::slice::par_for_each` over disjoint result slots.
All workers read a single immutable request. Results belong to logical
slots across edits, independent of the number or identity of host threads.
The owner validates in arrival order, sorts accepted results by slot
and performs all I/O.

A worker that only knows `a → A` can offer `Ab` at nine for input `ab`.
One that only knows `b → B` can offer `aB` at nine. With zero word and
transition costs, the owner can combine their hits to offer `AB` at zero.
Neither local sentence contains that answer.

The worker suite compares the complete B transcript and both T delivery
orders to Python and Rust, including errors. The Rust T model uses scoped
threads, retains slot tails, checks the combined edges against a fresh
scan and ranks the merged edges. For injected faults the comparison
models predict the rejection from the script. The valvalia owner corrupts
a real proposal and retries.

On Linux `sample.py` checks the pin's emitted valvalia IR. It follows the
call from the two-slot dispatch through the paired branches to both
closures and their searches, checks the join and paired slice recursion,
then samples `/proc/PID/task` while a native executable repeats a script
256 times per slot count. Each run checks the full output. Samples can
miss short jobs or span thread starts and exits.

Only spawn, join and parallel slice iteration were exercised here. In a
future phase API the messages could be match batches and proposed tails
grouped by producer, preserving producer and send order. A pool could keep
each slot's index and accepted suffix until a single shutdown. Rejecting
a stale pool response would leave earlier worker writes in place, so keep
new tails as proposals until acceptance. A stream should send an explicit
empty batch for a quiet slot since `None` retires that producer. The
converter must still check which dictionary IDs fit and what each costs.

## Why keep two per class?

Compare paths by score, then fewer choices, then the numeric ID sequence.
There are no end charges. Given one end position and class, every future
suffix adds the same fees to all prefixes and preserves that order. A third
prefix in the same class therefore cannot reach the final two. Across
classes the next fee can differ. The table keeps up to four links per row,
sorted globally and pruned within each class. Each link points into the
completed row at its start. Only the first two links in the final row
need reconstructing.

For `かみ` alone, 紙 costs zero and 髪 costs one. Appending `を` adds
four after 紙 and zero after 髪. The very first word changes. The mutation
test discards costlier homophones before extending a path. It must lose
髪を at one and select 紙を at four. Removing 髪 makes both versions
select 紙を at four. The partition tests add a second zero-cost word 神 in
class zero. Now even keeping the two cheapest prefixes overall would lose
髪 before its cheaper continuation appears.

The Rust model searches right to left, keeping two continuations per
preceding class. The Python oracle recursively generates full segmentations,
scores only leaves and sorts them. It covers all 16 subsets of four words,
31 readings of length zero to four and two fee tables. From checkpoint 6
onward each V record shares a dictionary and table across 31 readings.
Between them, V erases to the common prefix and appends one scalar at a
time. For each reading it scans a fresh paste and checks every retained and
new row against that result. The 128-command, work and output limits for
scripts also apply here, counting each reading as one command.

## Ownership checks

Checkpoint 12 adds a compiler suite. Run `check.py ENGINE --through 12`
for both suites, or add `--suite product` and `--suite ownership` in
separate invocations for independent timings. The latter checks file
inventory, expected valvalia code and line, positive values and Rust
diagnostic codes. Rust calls the same boolean cases from an asserting main.

The pairs cover returning a local spelling, growing a dictionary with a
live spelling, storing a temporary, overlapping mutable row loans, reusing
a moved index, abandoning a worker answer and borrowing into a saved reply.
The worker pair uses Rust scoped threads in the Rust check. Rust implicitly
joins the dropped scoped handle. Only valvalia requires the explicit join.

## Timed checks

`speed.py` sends the same four edit scripts to the two strategies in
[speed.vva](speed.vva) and to the Rust model with `--speed`. It checks
every output byte before showing nanoseconds. Each row in
`target/kanaconvert/speed.tsv` omits the mode and contains the dictionary
header, entries and valid append and erase commands. The timing entry
accepts up to eight such scripts. It needs `--grant clock` in addition to
input and out. It times index setup, conversion, rendering and cleanup
after parsing and before I/O. Compilation and process startup are excluded.

Comparisons count scalar key comparisons during lookup, including the
binary search and final arc test. Extensions count candidates before
pruning. Retained counts sum prefix lengths reused at each edit. Bytes
cover both paths after every edit and the `end` lines. Rust reuses the
indexed match rows but recomputes right-to-left continuations, so its
extension count differs from the forward table. The Python driver checks
the comparison, retention and byte counts in both implementations and
derives the forward extension count from the number of prefixes per class.

[Paste reduction](fixtures/paste.vva) isolates numeric formatting for two
256-word paths. Run it with the same compiler options and just
`--grant clock --grant out`. It prints the byte count and elapsed nanoseconds.

## Bounds

A batch has at most 2 MiB of input, 8,192 records and 16 MiB of response
data plus a possible final error. Each record has at most 32,768 bytes
before LF. Each dictionary has at most 96 entries with 1–32 reading and
1–64 spelling scalars. The input reading holds at most 256 scalars.
Individual costs stop at 1,000,000. Checked path sums stop at 512,000,000.
P stops after 4,096 attempted extensions. The ordinary table extends up
to four paths for each match, including the literal at each position.
Scripts allow 128 commands and 1 MiB of accumulated output. The work
budget is 65,536 units, charging each recomputed position the dictionary
size plus one. F spends more on preserved prefixes. A script that exceeds
a limit ends with a single error in place of its entire reply.
