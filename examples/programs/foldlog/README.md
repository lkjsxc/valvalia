# Fold Log

Fold Log counts repeated diagnostics in order of first appearance. Each output
line gives the count and the original diagnostic. The last line counts inputs
that did not match.

From the repository root, with `VALVALIA_COMPILER` set to the compiler path, run

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/foldlog/main.vva \
  --engine native --grant input --grant out < examples/programs/foldlog/demo.txt
```

```text
2 src/ice lake.vva:17:8: W0011 unused: frost
1 lib.vva:1:9: E4200 missing )
unmatched 2
```

The demo skips a build announcement and a line number with a leading zero.
A diagnostic has the form `FILE:LINE:COL: CODE MESSAGE`. The filename is
nonempty and contains no colon. Line and column are positive decimal strings
without leading zeros. The code is E or W and four digits. Each separator
space is literal. Every byte after the space following the code belongs to
the nonempty message, including any further spaces or colons.

Input is at most 128 ASCII lines of up to 160 bytes each, excluding LF.
The last LF is optional. Out-of-range input produces only `invalid input`.
With at most 128 entries, a linear search keeps the counts in insertion order.
The five captured strings and the original line all borrow the input buffer.

## Check

```sh
nice -n 19 ionice -c 3 python3 examples/programs/foldlog/check.py
```

The check uses `VALVALIA_COMPILER` or `valvalia` on PATH. Python splits the
lines and checks individual fields, then compares complete output on the
interpreter and native engine. Two temporary copies test different mistakes.

* Removing the column from the key merges columns 1, 2, 1 into one count
  of 3. [The fixture](columns.txt) ends without LF and should give 2 then 1.
* Making the code group noncapturing preserves the accepted text. The
  [regex literal](../../../docs/language.md#regular-expressions) now returns
  five elements including the whole match. The six-element pattern must fail
  with `E_TYPE`.
