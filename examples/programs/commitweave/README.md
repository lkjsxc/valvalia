# Commit Weave

A byte-oriented version store with its own wire format. Use an empty scratch
directory for each replay. Names are lowercase hexadecimal SHA-1 of complete
records. This is an exercise in identity and sharing on trusted fixtures.
SHA-1 is unsuitable for adversarial integrity checks.

## Records

Integers are unsigned big-endian. A record starts with a tag byte and a
four-byte payload length. No trailing bytes are allowed.

* `B` holds uninterpreted bytes.
* `T` holds a concatenation of entries. Each holds a one-byte child kind
  (`B` or `T`), a zero-terminated component and a 40-byte child name.
  Components are nonempty printable ASCII excluding space, slash, `.` and
  `..` as whole components. Sort by component with a trailing slash appended
  for directories.
* `C` holds a 40-byte tree name, eight-byte timestamp, one-byte parent count,
  that many 40-byte commit names and the remaining bytes as the message.

The input is a UTF-8 command per line. `splits TEXT` prints the digest for
every two-part split of TEXT. `record HEX` decodes and re-encodes a record,
printing its name and bytes or an error with a zero-based byte offset.

## Loose objects

The replay entry owns a Directory named `files`. Each object lives under its
first two hex digits with the remaining 38 as its filename. `put HEX` stores
a complete record, `read ID` opens and verifies it on disk, and `list` prints
the sorted names. Existing objects must be byte-identical. Use one writer
and a fresh directory. There is no recovery from a partial file write.
The `inspect` entry handles only `record` and `splits` without file authority.

## Work tree

`add PATH HEX` creates or replaces a file. `mkdir PATH` adds an empty
directory. Paths have at most 64 components. Parent directories are implicit.
`rm PATH` removes that file or subtree, including ancestors left empty.
`tree` writes a snapshot and prints its name. `walk ID` starts with a cold
cache and lists files and empty directories. In the fixture the driver
substitutes the last independently computed tree name for `@`.

The builder sorts full paths and groups adjacent paths with the same
directory prefix. It then orders child names with the slash rule before
encoding. The walk keeps outstanding subtree names on a stack and loads
one group of entries per advance. Consume a group before advancing again.
On the tested compiler an outstanding entry keeps the walker borrowed.
The analogous Rust Iterator implementation fails because its item type
promises a view for the full cache lifetime.

## Commits and branches

Each replay starts with an unborn `main`. Branch tips and the current branch
are in memory. `commit TIME SECOND MESSAGE` snapshots the work tree and
advances the current branch. Use a decimal u64 timestamp greater than both
parent timestamps and `-` for no second parent. A merge names a distinct
second tip and records the current work tree as its resolution. A message
runs to the end of its line.

`branch NAME` copies the current tip without switching. A branch name is
one path component other than `-`. `checkout NAME` replaces the work tree
with the selected snapshot, discarding uncommitted changes. `refs` prints
the current branch followed by the sorted table.

From the repository root with a compatible valvalia executable selected,
run a standalone log in a new directory.

```sh
mkdir -p target
objects=$(mktemp -d target/commitweave.XXXXXXXX)
"$VALVALIA_COMPILER" run examples/programs/commitweave/main.vva --engine native \
  --grant input --grant out --grant files="$objects" \
  < examples/programs/commitweave/fixtures/refs.txt
```

The fixture driver needs Python 3, Rust 2021 (`RUSTC` defaults to
`$HOME/.cargo/bin/rustc`) and system libcrypto for the independent Rust
SHA-1 witness. Python uses hashlib and constructs its own record bytes.

## History

`log` starts at the current branch. A max-heap orders reachable commits by
descending timestamp, breaking ties by descending name. The strict parent
time check ensures no later commit is hidden behind an earlier child.
The walk marks each arena slot on enqueue, so shared ancestors appear once.

`log PATH` selects commits that changed the file or subtree under PATH
relative to their first parent. A root compares with the empty tree.
The stored closure matches complete path components. It compares the
selected leaves, including explicit empty directories, on both sides
so deletions count. An `end` line reports how many commits matched.

## Tree diff

`diff OLD_BRANCH NEW_BRANCH` compares the two tips. Output is sorted by
path. A, D and M mean added, deleted and modified. A trailing slash marks
an explicit empty directory. A file replaced by a directory is a deletion
and one or more additions.

`loaded` counts distinct tree objects fetched from the loose store into a
fresh cache. Commit lookup uses the existing arena. Blobs are compared by
name. Equal tree names stop descent before either side is opened. The Rust
check walks both complete snapshots and counts unique tree names at paths
where the two directory maps disagree.

## Line edits

`lines OLD_PATH NEW_PATH` reads two files in the work tree. Use `add PATH`
without data for a zero-byte file. Split on LF and keep the terminator,
leaving other bytes untouched. Each step prints `=`, `-` or `+` and the
hexadecimal bytes of one line. The final `edits` line gives the number of
insertions and deletions and the reconstructed blob in hex.

A longest common subsequence gives a shortest script with unit insertion
and deletion costs. Equal lines take priority, then deletion wins a tie.
Two rows of lengths and a byte of traceback per pair of lines bound the
table. More than 4,194,304 pairs returns `line-grid` before allocation.
The applier checks context and source exhaustion without using the target.

## Byte deltas

`delta BASE_PATH TARGET_PATH` prints an encoded stream and its reconstruction
in hex. `apply BASE_PATH HEX` decodes an arbitrary stream against a work-tree
file. The first u32 gives the reconstructed length. Each command starts
with an ASCII tag.

* `C` carries a u32 source offset and a u32 byte count into the base.
* `I` carries a u32 byte count followed by literal bytes.

Counts must be positive. The decoder rejects out-of-range copies, short
operands, unknown tags and disagreement with the declared total. It checks
the remaining base length before adding an offset and count. The encoder
limits both inputs to 16 MiB. The decoder limits the output to 16 MiB.
It allocates incrementally as commands pass validation.

For a target position, use the first occurrence of its four-byte seed in
the base with room for at least ten bytes. Extend while equal. Emit a copy
for ten or more bytes and coalesce adjacent literals. This greedy choice
makes streams deterministic and does not guarantee minimum size.

## Pack and layered reads

`pack` writes `objects.cwp` from the replay arena, reopens it and checks
every reconstructed record against both the arena and its loose file.
It prints the index in name order, then the object count, delta count and
maximum depth. Repacking replaces the previous file. `get ID` consults this
file first and falls back to a loose read only for an absent name. Both
sources verify the complete record name before returning the bytes.

The file starts with `CWP1` and a u32 object count. Each 52-byte index row
holds a 40-byte name, absolute u32 offset, u32 payload length and u32 base
rank. Names increase strictly. Payloads immediately follow the index in
the same order, with no gaps, overlaps or trailing bytes. The maximum file
length is 4,294,967,295 bytes. The reader holds the whole file in memory.

Base 0xffffffff means a complete framed record. Other bases are earlier
zero-based ranks and the payload is a byte delta over the complete base
record. Blob candidates form groups of five in name order, ignoring trees
and commits. Each group begins with a full record. Try the previous blob
for the others and keep a delta only if smaller. Depth is at most four.
Names of intermediate bases are checked during expansion.

The fixture uses `get @PATH` as shorthand for a name calculated by the
driver. It exercises a packed hit and a later loose addition, then the
driver separately corrupts a record, a base rank and the final extent.

## Timed workload

The `speed` entry takes the regular replay grants plus `--grant clock`.
Its driver generates 2,000 edits of one numbered text line in file `f`.
Every edit is distinct. Each run uses an empty directory. Timed intervals
are elapsed monotonic nanoseconds inside the executable.

1. Replay add and commit commands and write 6,000 loose objects.
2. Produce the complete log string from the last commit.
3. Hash, compress and write the pack from the arena.

Generation, compilation, final trace output and independent comparisons
are outside the timed intervals. Python verifies all 6,000 loose files,
the complete log and the entire pack for each implementation. Rust uses
`rustc -O`, system libcrypto, an ordered store and a separate traversal
that sorts the reachable set. valvalia uses the regular replay path,
including command reply formatting, a hash map and a heap. These numbers
measure the implementations together with filesystem and scheduler costs.

```sh
python3 -B examples/programs/commitweave/speed.py interpreter
python3 -B examples/programs/commitweave/speed.py native
```

For a shorter trial use `--count 12`. The regular check through stage 11
also runs [a reduced timing case](fixtures/rotations.vva) for the three
constant rotation distances in SHA-1 and checks its answer independently.

### Observations on devmain

Elapsed milliseconds for the same 2,000 edits, one run per row with the
679b0d410 compiler. The Rust control used rustc 1.97.0. Each engine had
its own Rust control. These shared-host observations include scheduling
variation. In particular, the native repack was slower in the final run.

| Implementation | Commits | Log | Repack | Total |
| --- | ---: | ---: | ---: | ---: |
| Interpreter before | 224675.790 | 42623.297 | 233726.475 | 501025.562 |
| Interpreter after | 207752.149 | 43460.353 | 198882.243 | 450094.746 |
| Rust with interpreter after | 72.199 | 0.815 | 7.058 | 80.073 |
| Native before | 118.402 | 6.595 | 23.052 | 148.049 |
| Native after | 106.129 | 8.117 | 29.482 | 143.728 |
| Rust with native after | 81.780 | 1.255 | 12.895 | 95.930 |

The stage 11 interpreter/native ratio was 3,131.6. Commit creation was the
largest interval in both final runs. The first trial replaced fixed
rotations alone. It improved the small case but took 506,038 ms and
160 ms overall. The final version also selects a Boolean function and
constant once per 20-round phase and assembles big-endian words directly.
The baseline used the stage 10 version of `digest.vva`
with the same benchmark driver. To reproduce it, copy the program to a
scratch directory, replace only that file with its pre-change version
and run the copied `speed.py` from the repository root.

Stage 13 repeated the same sequential timing workload. The interpreter
took 464,698.426 ms and native took 154.817 ms, a ratio of 3,001.6.
Repacking was now the largest interpreter interval at 216,710.978 ms.
Commits still dominated native at 129.037 ms. The native total exceeded
the baseline on this repeat, so the small native improvement in stage 11
did not hold across runs.

## Ownership probes

The [five passing programs](fixtures/borrows/) use the same source for
valvalia and Rust. Stage 12 runs both copies and [exchanges two adjacent
lines](probes.py) to create each failing copy under `target/`. The check
requires a diagnostic from both compilers at the specified line and column.

| Invalid operation | Site | valvalia | Rust |
| --- | --- | --- | --- |
| Evict the object behind a live entry | 5:5 | E_BORROW | E0502 |
| Drop the store before advancing its walk | 13:10 | E_BORROW | E0505 |
| Borrow the ref table twice for mutation | 5:16 | E_BORROW | E0499 |
| Append to a writer consumed by finish | 8:5 | E_MOVE | E0382 |
| Drop the path before invoking its filter | 4:10 | E_BORROW | E0505 |

## Parallel pack

`pack forward` and `pack reverse` submit the same objects in increasing
or decreasing digest order. The two halves share a read-only arena and
a plan of base ranks. Each half hashes every record it receives and tries
the same byte deltas as the sequential encoder. After joining, the caller
consumes results in increasing rank order, including any errors. Only the
caller writes the index, opens files or emits output. The parallel path
retains all encoded payloads until the join.

Add `--grant threads=2` to the replay command to allow a second thread.
The interpreter executes the two calls in order. Native Linux x86-64 may
also serialize when the grant is absent or worker creation fails. The
ordinary `pack` command always uses the sequential loop.

Stage 13 replays the object and history fixtures into fresh directories
in both submission orders and compares each complete pack to the sequential
file. The native test also builds a standalone copy and samples the Linux
`/proc/PID/task/TID/schedstat` of that child. It requires positive CPU time
on a second thread during a larger 33-blob reverse pack. A restricted procfs,
serial fallback or missing the worker during sampling can fail that check.
The program itself cannot observe its schedule.

## Cumulative checks

From the repository root with `VALVALIA_COMPILER` set, select a cumulative
stage with `--through`. Stage 4 and later also run a separate tree ordering control.

```sh
set -e
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B examples/programs/commitweave/check.py "$engine" --through 13
done
```
