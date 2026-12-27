# Branch Box

Branch Box merges three flat directory snapshots in memory. In the [demo](demo/commands),
base contains `k` with one byte, left deletes it and adds `note`, and right empties
`k`. The first export fails. Choosing right keeps an empty `k`. Undoing and
choosing left removes it. Both exports retain `note`.

From the repository root, export `VALVALIA_COMPILER` to a valvalia executable.
The stream includes binary data, so the demo displays it with `od`.

```sh
p=examples/programs/branchbox
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant base="$p/demo/base" --grant left="$p/demo/left" \
  --grant right="$p/demo/right" --grant input --grant out \
  < "$p/demo/commands" | od -An -tc
```

## Inputs and merge

Each ReadDirectory root may contain up to 32 regular files, up to 4096 bytes
each and 32768 bytes total. Names are 1–48 ASCII bytes. NUL and slash are
forbidden anywhere and the names `.` and `..` are reserved. Contents are
arbitrary bytes. Each root is listed once. Each file is read in one pass on
one descriptor with a one-byte overrun probe. Keep roots stable during
scanning. There is no atomic snapshot across files. An invalid entry,
failed read or exceeded bound ends the run with
`reject base`, `reject left` or `reject right`. Nothing is written to disk.

[Block storage](blocks.vva) interns zero-padded 64-byte arrays across all
roots by comparing complete blocks within each bucket. A file records its
logical length and a vector of shared blocks. Empty files use no blocks.
[Merge](merge.vva) visits the sorted union of names. Absence is a separate
value. Equal sides win, a side unchanged from base yields to the other, and
every remaining disagreement needs a choice. Each successful choice adds
a revision sharing the previous file bodies. Undo drops the newest revision.
The [snapshot trait](snapshot.vva) lets the same lookup read borrowed input
entries and owned revisions. All state expires when the process exits.

## Stream format

Commands and report lines use ASCII with LF terminators and single spaces.
Names in lines are lowercase hex of the original bytes, so `6b` names `k`.
Numbers in lines are decimal. All sorting uses original name bytes.

Before commands, [comparison](compare.vva) reports left (`L`) then right (`R`).
Each line starts with the side and a space. For each base name in order it
emits `modify NAME`, `remove NAME` or `rename NAME NEW`, skipping equal files.
Common names are reserved first. A removed file pairs with the first unused
new name with identical contents. Remaining additions follow as `add NAME`
in order. Renames are advisory. The final line `blocks N` counts unique
padded blocks.

[Commands](commands.vva) accept at most 64 records of up to 106 bytes each
before LF. B, L, R and M denote base, left, right and the current merge.

| Command | Response |
| --- | --- |
| `list` | `pending N` followed by N sorted name lines |
| `preview SIDE NAME` | `bytes N` followed by N raw bytes, `missing` for absence or `conflict` for a pending M path |
| `choose SIDE NAME` | B, L or R, including deletion if absent. Returns `ok` for a pending path or `unchanged` otherwise |
| `undo` | `ok` or `unchanged` if there is no choice to undo |
| `export` | `unresolved N` if N conflicts remain, otherwise `archive N` followed by N raw bytes |

No separator follows a raw payload. A malformed or unterminated record ends
processing with `reject command`. Extra input after command 64 yields
`reject limit` and a stream read failure yields `reject input`.

An [archive](archive.vva) starts with a one-byte file count. Each entry in
ascending order has a one-byte name length, the raw name, a two-byte
big-endian body length and the raw body. An empty tree encodes as `00` in
hex, a tree containing just empty `k` as `01 01 6b 00 00`.

## Checks and sources

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/branchbox/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/branchbox/check.py native
```

[The oracle](check.py) uses whole byte strings, a missing sentinel and deep
copies for undo. It compares change reports, previews, conflicts, parsed
entries and canonical bytes, then checks the input trees. It exercises all
27 missing/empty/one-byte triples and checks that treating absence as empty
in a scratch copy wrongly permits the first export.

[The guard probe](guard.vva) sends runtime input to the real padding helper.
Its [function contract](../../../docs/language.md#function-specifications)
accepts 64 bytes and traps at 65 with R0009. Ordinary Rust or C slices alone
carry no such checked function precondition. The production path splits longer
files before calling the helper. This contract constrains chunk lengths and
leaves the merge rule to the oracle.

The bounded scan and one-use rename pairing adapt Twin Paths at `18cdb77ff`.
The Rc snapshot technique builds on Block Fork at `54033dac3`. Inspect the
originals with `git show 18cdb77ff:examples/programs/twinpaths/main.vva` and
`git show 54033dac3:examples/programs/blockfork/main.vva`.
