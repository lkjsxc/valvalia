# Patch Yard

Restore a switching yard by choosing a socket on each panel for each channel.
A socket belongs to exactly one channel. Every pair of sockets on the same
channel needs a direct link. A token can then take any sequence of switches
and return to its original socket.

From the repository root, set `VALVALIA_COMPILER` to a valvalia binary.
The entry takes only standard input and standard output.

```sh
p=examples/programs/patchyard
cat "$p/levels/turntable.txt" "$p/demo.txt" |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter --grant input --grant out
```

[Turntable](levels/turntable.txt) has one solution. The [demo](demo.txt)
starts with a locally legal dead end, undoes it, finishes the board and
travels from C2 through B1 and A3 back to C2. [Bypass](levels/bypass.txt)
has two solutions. [Junction](levels/junction.txt) has four, and only two
of the three locally legal sockets work in its first empty cell.

## Records

Use one UTF-8 record per line, at most 128 bytes before LF. Surrounding
whitespace and blank lines are ignored. Start with `yard P N` for three
or four panels and two to four sockets per panel. Panels are A through C
or D. The channels are numbered 1 through N in panel A socket order.

Give one matrix per pair in alphabetical order (AB, AC, AD, BC, BD, CD,
omitting D pairs if absent). In `BC 01 10`, row 1 connects B1 to C2
and row 2 connects B2 to C1. Links work both ways. Each of the N rows
has N bits. Follow the matrices with zero or more lines like `fix C13`
to lock socket 3 on panel C into channel 1. End the level with `play`.
The maximum level length is 20 records including the header and `play`.

A valid level produces `state` followed by one digit string per panel
in channel order. Zero means empty. Send up to 128 commands, including
queries and rejected commands. Use `end` between sessions. EOF also closes
the last session.

| Command | Result |
| --- | --- |
| `B12` | Set or replace panel B channel 1 with socket 2 and return the state. |
| `B10` | Clear that cell and return the state. |
| `undo`, `redo` | Move one edit backward or forward and return the state. |
| `count` | Return the exact number of completions. |
| `hint` | Return `dead i`, `full`, a forced placement or a cell and its viable sockets. |
| `travel C2 BAC` | On a full board, return the starting socket and arrivals for 1 to 16 panel letters. |
| `replay` | Return the active edit tokens in order. Session close saves this record too. |

To replay, append the tokens after `replay` to the same level, one per
line. A successful edit discards redo. Locked cells, unchanged values,
collisions and missing direct links give `error line reason` without
changing history. Line numbers count nonblank records from the current
header, starting at one. A malformed level, invalid text, oversized line
or exceeded command limit stops processing that session until `end`.

Hints prefer the first forced empty cell in panel then channel order.
If none is forced, the first empty cell gets every viable socket in order.
On an impossible board, `dead i` gives the earliest active edit that left
no completion, even if a later clear temporarily restored feasibility.
Zero identifies a level that was impossible before any edit.

## Search and checks

[Propagation](candidates.vva) removes panel permutations without a partner
on another panel. The [traversal](search.vva) checks each new row against
the entire prefix. A is fixed, leaving at most 24³ complete assignments
per traversal. The [counter](analysis.vva) runs it directly. For widths
two and three it also compares every board in order with the suspended
traversal. Hints consume that same traversal incrementally. Two distinct
witnesses settle a cell's ambiguity. Only the first open cell needs all
its viable values. The consumer can drop the continuation as soon as it
knows the answer.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/patchyard/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/patchyard/check.py native
```

The [oracle](check.py) enumerates complete products of permutations and
compares the records, including routes across every ordered panel triple.
It also runs a temporary copy under `target/` checking only neighboring
panels. That copy must change the [crossed](fixtures/crossed.txt) count
from zero to one while keeping the [straight](fixtures/straight.txt)
count at one.
