# Rope Span

Run from the repository root with a prebuilt valvalia in `VALVALIA_COMPILER`.

```sh
printf '%s\n' 'set leaf🌱\n' | "$VALVALIA_COMPILER" run examples/programs/ropespan/main.vva --engine native --grant input --grant out
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py interpreter --through 10
nice -n 19 ionice -c 3 python3 -B examples/programs/ropespan/check.py native --through 10
```

The driver needs Python 3 and rustc. One UTF-8 command per LF-terminated line.
`set TEXT` packs greedy leaves of at most 64 bytes. Escape LF, CR and backslash
as `\n`, `\r` and `\\`. Each reply gives `ok BYTES SCALARS LFS |TEXT` after
checking the summary. The log and output must fit in memory.
Use `left TEXT` to prepend and `right TEXT` to append. Each reply checks AVL balance and cached heights as well.
`split BYTE` reports the two byte lengths and escaped halves, rejoins and shows the result. Invalid offsets report `outside` or `continuation` with unchanged state.
`insert A TEXT`, `delete A B` and `replace A B TEXT` use byte offsets and half-open ranges. Reversed ranges fail before checking A then B.
`locate BYTE` and `byte LINE COLUMN` map zero-based scalar columns. Only LF starts a new line. CR counts as a scalar.
`chunks -` alternates front (0) and back (1), then shows the reassembled text. Each slice borrows the tree directly.
`mark ID A B` adds a nonempty span on scalar boundaries. `unmark ID` removes it. IDs must be unique. A marks reply shows the maximum end and records in start/ID order. `set` clears all marks.
`point X` and `range X Y` list sorted IDs intersecting a byte or a half-open interval. Empty and reversed windows return none. `band LOW HIGH X Y` also restricts IDs to [LOW,HIGH).

An edit first deletes [A,B). Endpoints inside that interval collapse to A,
later ones shift left, and a span reduced to a point disappears. Inserting at
A then moves starts at or after A and ends strictly after A. This excludes
insertions on either outer edge. If there were marks before an edit, its
reply includes the resulting marks before the text, even on refusal.

`save ID` retains an immutable version. `load ID` switches the working copy,
`view ID` shows a retained version, and `forget ID` releases it. `shared ID`
checks actual Rc identity anywhere between the saved and live text trees.
A same-byte-count replacement inside one leaf uses copy-on-write down its path.
