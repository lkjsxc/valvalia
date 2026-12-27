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
byte, borrows each span from the input and writes decoded operations directly
into the trace. It consumes each complete fragment eagerly. The owned parser
keeps up to 32 parameters with six parts each, a 1,024-byte OSC command or a
128-byte DCS cursor report. It preserves avt's CSI wrapping and DCS overflow
rejection. This example stops before terminal execution. It has no screen,
scrollback, PTY or general operation encoder.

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
