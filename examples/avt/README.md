# Resume an unfinished ANSI escape

Save the parser after `ESC [ 31`, restore it and send `m!`. The first fragment
prints nothing. The second selects red and prints just the exclamation mark.

```sh
printf '\033[31\376m!' | target/valvalia run examples/avt/main.vva --grant input --grant out
```

```text
.
Sgr [SetForegroundColor(Indexed(1))]
Print !
.
```

[The reader](main.vva) accepts UTF-8 on stdin. Three bytes outside UTF-8
end a fragment. FF continues, FE dumps the pending command and feeds the
dump into a fresh parser, and FD starts a fresh parser. EOF finishes any
remaining text. Each fragment must be valid UTF-8 on its own. A line with
a single dot ends its trace. Input and trace storage grow with the fragment.

[The parser](ansi.vva) is a translation of the ANSI decoder and continuation
dump from [asciinema avt](https://github.com/asciinema/avt/tree/eb5a8f47a23d929fdf7d0e942923052eac38ef04/src),
© 2019 Marcin Kulik, [Apache-2.0](LICENSE). It scans printable spans byte by
byte, borrows each span from the input and sends typed operations to the
trace writer or the terminal. It consumes each fragment eagerly. The parser
keeps up to 32 parameters with six parts each, a 1,024-byte OSC command or a
128-byte DCS cursor report. It preserves avt's CSI wrapping and DCS overflow
rejection.

## Follow the screen through a resize

Feed ten characters into eight columns, then shrink to six columns. The
cursor moves from column 2 to column 4 on row 1 (zero-based). The next
character follows the reflowed text.

```sh
printf 'abcdefghij\3776x3\374\033[31m!' | target/valvalia run examples/avt/screen.vva --grant input --grant out
```

[The snapshot reader](screen.vva) starts with an 8×3 screen and four rows
of history. FF feeds text, FE also restores the parser while keeping both
buffers, and FD starts a new terminal after the snapshot. FC ends a resize
record such as 6x3 (two decimal u16 values, each raised to at least one).
Only this record resizes the screen. As in avt, an application request
such as CSI 8;3;6 t has no effect on the dimensions.

Each frame starts with dimensions, active buffer (0 primary, 1 alternate),
visibility, cursor keys, bracketed paste, insert and newline modes. The next
three lines hold the live and two saved cursors (column, row, origin, wrap,
pen), with a dash for an absent save. Then come margins, character sets and
tab stops. On the alternate screen the primary cursor follows. Each buffer
starts with a history count. Retained rows precede visible rows. A plus
starts a soft-wrapped row and a vertical bar starts a hard-ended row.
A dot marks a single cell, > and < the two halves of a wide character.
Each row starts with the default pen. Brackets record changes to foreground,
background, intensity and attribute bits (italic, underline, strike, blink,
inverse, low bit first). A dot line closes the frame.

[Terminal](terminal.vva) and [buffer](buffer.vva) translate avt's engine,
tabs, character sets, rows, cells and pens. The primary buffer reflows both
live and saved positions. The alternate buffer clips rows. Eviction runs
after a whole feed or resize. Storage grows with dimensions, text and rows
scrolled during the call. The reader expects well-formed records that fit
the available memory. It omits anchors, observers, a full terminal dump
and PTY access. Parser restore leaves scrollback in memory.

## Check against Rust

From the repository root, with Python 3, Git and Rust 1.97 on PATH, pass a
local Git clone of avt containing the linked commit.

```sh
python3 examples/avt/check.py target/valvalia /path/to/avt
```

[The check](check.py) reads the four Rust files by commit and compiles
[the reference reader](reference.rs) with rustc alone. It compares every
operation and fragment boundary on both engines, including the print runs.
It checks continuation through subsequent operations without comparing the
dump bytes. Cases include avt's continuation examples, split colors, OSC
shell markers, DCS cursor reports and 163 next characters from each of 14
states.

A temporary variant discards the dump. It must run and produce the fresh
parser's `Print m!` instead of the red selection and `Print !` above.
[The buffer example](reuse.vva) consumes a borrowed run before clearing its
input. Moving the clear before the last use must fail with `E_BORROW`.

### Check terminal snapshots

Supply the local [unicode-width 0.2.2](https://crates.io/crates/unicode-width/0.2.2)
crate archive and Python 3.12 as well.

```sh
python3 -B examples/avt/check_screen.py target/valvalia /path/to/avt /path/to/unicode-width-0.2.2.crate
```

[The screen check](check_screen.py) verifies the archive digest, rebuilds
[the width table](width.vva) with [the generator](widths.rs) and compares
the bytes. As in avt, only scalars of width two take two cells.
[The Rust reader](screen_reference.rs) feeds the pinned Terminal continuously.
The check appends a read-only [snapshot method](inspect.rs) to the temporary
engine module so it can also compare private modes, pens and saved cursors.

Both engines must match 8,311 frames from the parser inputs, focused screen
cases and seeded edits. The check runs an edited resize that leaves the old
column in place. Only the cursor column may differ from Rust in that example.

[The abduco session viewer](../abduco/README.md#keep-a-screen-across-clients)
uses the same [snapshot writer](snapshot.vva) for a child running on a PTY.
