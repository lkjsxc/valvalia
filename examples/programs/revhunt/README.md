# Revision Hunt

One UTF-8 request per line on standard input. Write revisions in topological
order as NAME or NAME:PARENT,PARENT, then a pipe and a semicolon-separated
script. Names are 1–24 ASCII letters, digits, underscores, hyphens or dots.
Use 2–32 revisions with up to 12 parents each. Only the first has no parent,
only the last has no child. IDs start at zero. The graph command prints IDs
and direct parents. Errors identify a revision position or a command number
(starting at one). Requests allow 16 KiB, 96 commands and 256 KiB of output.

From the repository root with VALVALIA_COMPILER pointing at the binary beside library/

```sh
p=examples/programs/revhunt
echo 'R A:R B:R T:B,A | graph' | "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out
python3 -B "$p/check.py" interpreter --through 2
python3 -B "$p/check.py" native --through 2
```

The check also builds the independent witness with rustc and saves input and
expected and actual answers under target/revhunt.

The causes command prints every possible introduction with a route to the
tip. At each step back it chooses the smallest parent ID reachable from the
cause. Failure propagates through either parent.
