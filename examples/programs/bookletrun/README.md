# Booklet Run

Plan and check the two passes of a manual duplex print job. This program
only reads a batch from stdin and writes plain text to stdout. No printer
is contacted.

From the repository root, set `VALVALIA_COMPILER` to a compiler with a
sibling `library` directory.

```sh
D=examples/programs/bookletrun
V="$VALVALIA_COMPILER"
"$V" run "$D/main.vva" --no-store --library-dir "${V%/*}/library" --engine native \
    --grant input --grant out < "$D/fixtures/duplex.in"
python3 -B "$D/check.py" interpreter --through 4
python3 -B "$D/check.py" native --through 4
mkdir -p target
rustc --edition=2021 -O "$D/reference.rs" -o target/booklet-reference
target/booklet-reference < "$D/fixtures/duplex.in"
```

## Job lines

One UTF-8 line per independent job. Separate words with whitespace.

```text
MODE JOB PAGES COPIES SECTION TRAY
```

Numbers are positive decimal with maxima 1000000000, 1024, 8, 64 and 128
respectively. SECTION and TRAY count physical sheets. The ceiling of
PAGES/4 times COPIES must fit in 512 sheets. This bounds the padded page
count at 2048. Numbers and keys start at one, except zero is a blank page.
The batch limit is 1 MiB and 2048 lines. A byte or UTF-8 failure rejects
the batch. A line limit stops after the first 2048. An input error names
the one-based line and word, then a reason. No partial job is printed
for a malformed line.

* `sections` shows each section's copy, section number, first page, page
  count, sheets and blanks. The key lines associate a zero-based storage
  index with the copy, section and depth from the outside.
* `proof` prints each key followed by front left and right, back left and
  right. `inspect` takes those four numbers per key after the six header
  fields in key order. Both report the pages after folding including blanks.
* `plan` assumes every feed succeeds. A job header repeats the parameters
  and gives the key count. Each `ok` line gives the sheet serial, three key
  fields, F or B, then the left and right page. Follow these lines in order.
  The last front on a tray is the first back. Keep each pair in its
  printed orientation. A new front batch starts after the last back.

For example the second job in [duplex.in](fixtures/duplex.in) uses one
tray. Feeding the backs in the order of the fronts would print page 4
after page 1. [duplex.out](fixtures/duplex.out) shows both capacities.
The check makes that one change in a scratch copy and requires the exact
wrong reading order. Python builds the pages by turning blank leaves and
tracks physical serials on a separate stack. The Rust comparison uses
scoped threads for independent sections and its own physical stack.
