# Build Mill

Run from the repository root with VALVALIA_COMPILER pointing to valvalia.

```sh
b=examples/programs/buildmill
mkdir -p target
work=$(mktemp -d "$PWD/target/mill.XXXXXXXX")
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$b/main.vva" --engine interpreter \
  --grant src="$PWD/$b/fixtures/src" --grant work="$work" --grant input --grant out < "$b/fixtures/demo"
nice -n 19 ionice -c 3 python3 -B "$b/check.py" interpreter --through 3
nice -n 19 ionice -c 3 python3 -B "$b/check.py" native --through 3
```

The [demo](fixtures/demo) builds a diamond. Stdin is UTF-8, at most 65536 bytes.
Start with `build GOAL` or `dry GOAL`, where `*` selects everything.
Each subsequent line is `NAME OUTPUT RECIPE OPTION INPUT...` split on ASCII
whitespace. Names and outputs are unique basenames of 1–48 ASCII letters,
digits, periods, hyphens or underscores, excluding dot and dot-dot.
Use @NAME for target results and slash-separated components relative to
the stable read-only source root for files (128 bytes maximum).
All target references and cycles are checked. Only selected sources are read.
Among ready targets the smallest name in byte order runs first.

- `copy -` takes one input.
- `join HEX` inserts a separator of up to 32 bytes in lowercase hex, or - for empty.
- `archive -` prefixes each item with its two-byte little-endian length.

Limits are 32 targets, 1–64 inputs per recipe, 64 distinct sources of up to
2 KiB each, 64 KiB total source and 16 KiB per output. Order and repeats matter.
A dry run computes proposed bytes in memory. Stdout records actions and generation,
or `error OP POSITION` with one-based declaration number or zero for global errors.

Use a separate empty private work root and a single writer. Consumers read the
one-byte binary selector `current` (1 or 2) then open `files1` or `files2`.
Zero in the log means nothing published. The inactive directory is disposable.
A rename selects a fully staged generation. Coordinate readers before recycling
the old slot. No power-loss durability or concurrent tree changes are assumed.

## Reuse

Each slot also has a cache directory named `cache1` or `cache2` with a record
per selected target, keyed by name. MILL02 and a one-byte recipe code precede
five fields (output basename, separator, ordered inputs, dependencies, result). A field is a
little-endian u32 length followed by bytes. The inputs field contains a u32
count then pairs of identity and content fields. Read at most 128 KiB per record.
Use an exclusively owned work root. Exact comparison detects stale artifacts,
incomplete records and version mismatches. This is not authentication against
someone who can rewrite private state.

Decisions appear in build order. A hit requires exact equality, including the
actual output. Miss reasons are cold (no generation), absent (unreadable
record), damaged (framing/version), recipe, output, options, dependencies, inputs or artifact.
A complete hit with the same file set leaves the selector unchanged.
A subset goal publishes only its selected closure, even when it all hits.
The check makes a scratch copy and sorts just the input pairs in its key.
The same clean builder must then catch the erroneous hit after reversing a join.

## Discovery

The [include fixture](fixtures/includes) uses `expand -` with one source.
Replace an entire `!include PATH` line including its LF or CRLF with the
recursively expanded bytes of PATH. The directive also works at EOF.
The spelling requires one ASCII space, no indentation or trailing spaces.
Bare `!include` is an error. Other lines pass through verbatim. Paths use
the source grant root even in nested files. Count the root in the limits of
16 active files and 256 visits per expansion. Active repeats are cycles.
The 16 KiB output bound applies during expansion. Each distinct file is
read once per invocation and shared by all jobs.

The dependencies field for expansion is a sequence of path and raw content
field pairs in first-visit order. Rediscovering it from scratch drops removed
edges. A switch between equal fragments reruns the expansion but can leave a
downstream recipe eligible for reuse. Other recipes have an empty dependencies
field. A failed expansion never reaches publication.
