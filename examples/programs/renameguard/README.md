# Rename Guard

From the project root, set `VALVALIA_COMPILER` to the absolute compiler path.
The adjacent library must match it. The program treats both inputs as data.

```sh
p=examples/programs/renameguard
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant args --grant files="$p/fixtures" --grant out -- capture.py inspect.cmd
mkdir -p target
rustc --edition 2021 -O "$p/reference.rs" -o target/rename-rust
for engine in interpreter native rust; do
    python3 -B "$p/check.py" "$engine" --through 12
done
```

Give one to 64 source and script path pairs relative to the read-only grant.
Each script has one command per line. `tokens` lists number, byte start and
exclusive end, line, column, nesting depth and spelling. Bytes and depth start
at zero, other counts at one. `export` writes a length line, the exact bytes
and a framing newline. Each transcript ends with `end`. No input is executed
or overwritten. The Rust witness expects trusted fixture paths.

Source is printable ASCII and LF. Comments start with #. Indent code with
four spaces per level. Names start with a lowercase ASCII letter followed by
lowercase letters, decimal digits or underscores. No Python keywords as names.
Decimal integers have no leading zero except 0 itself.
Limits per pair are 8192 source bytes, 16384 script bytes, 1024 tokens,
16 indentation levels, 128 nonempty commands and 1 MiB of answer text.

One statement header or assignment per line. A module contains assignments
and functions. A function has distinct plain parameters and at least one
statement, including nested functions or `return expression`. An assignment
has one name on the left. Use decimal integers, names, parentheses, addition
and calls by name with positional arguments. No trailing commas. Nest
expressions at most 16 levels. Syntax errors give the first unexpected token
or the position after the last token on an incomplete line.

`names` shows token number, line, column, role, spelling, identity, lookup
path and byte offset. Each block binds a name throughout, including before
its first assignment. Repeated sites share the first site's number. A miss
is `?spelling`. Paths go from the innermost function's name token towards
the module (0), stopping at the owner. A function binds in its parent.
These are static results. A read can still fail at run time.

`inspect OFFSET` selects any byte of a name and shows all of its binding
sites and reads in order. External reads group by spelling.

`preview OFFSET TARGET` selects through any site or read. A successful
preview lists only changed tokens with token number, old half-open byte
range and exact old and new spellings. The proposed source is parsed again.

Every name must keep its identity, including sites and untouched reads.
A conflict gives the first changed token, original line, column, spelling,
then the old identity and path followed by their replacements.
Run `python3 -B "$p/mutant.py" interpreter edited` to check that skipping
untouched names wrongly accepts the capture fixture. Use `correct` for the
unmodified program and repeat with `native`.

More `OFFSET TARGET` pairs on the same line select distinct bindings in
the original document. Substitutions are simultaneous. Two bindings can
swap names even if either substitution alone would merge them.

Every preview starts with `request DOCUMENT REVISION REQUEST`.
`apply DOCUMENT REVISION REQUEST` requires the latest successful preview,
the same source and exactly that label. Another preview cancels it, even
on rejection. `undo` restores the previous bytes at a fresh revision.
`reopen` keeps the current bytes in a new document and clears history.
`state` shows the document and revision (initially 1 and 0). Requests
start at one and keep increasing for the input pair. Only `export` writes
the document bytes to stdout.

`audit` parses again and compares every answer with cold resolution. Its
index row reports functions including nested ones, binding sites inside
them, the spelling taken from the middle top-level function after dropping
the index (`-` when empty), and functions retained during rebuilding. The
cache row reports top-level functions revisited, hits, token positions
rebased and logical summary bytes. A hit requires identical function text
from `def` through its last token at the same function ordinal and identical
module lookup results including misses. Only function interiors are cached.
The byte count assumes three 64-bit header words plus source, two per
dependency plus spelling, and three per name plus one per path element.
It excludes allocator overhead.

`replace N SOURCE` replaces the Nth top-level statement (from one).
Use `|` for a newline in SOURCE. A literal pipe cannot be entered in
this command. Replacement covers the statement's physical lines including
its last comment, excluding the last LF. The fragment must parse as one
statement. Fragment errors are relative to its first byte. The complete
result must also parse. Failure leaves any pending preview usable.

## Measuring resolution

`python3 -B "$p/check.py" native --through 11 --part speed` runs the
measurement entry. Substitute `interpreter` or `rust` for the other routes.
Use `--part cases` to run just the cumulative editing fixtures. The default
runs all applicable checks. The measurement entry takes an extra `clock`
grant. It first compares the full names output on both versions in each
pair. Four timed revisions alternate between the two parsed trees. Cold
rebuilds all summaries. Reuse validates the previous revision's summaries
and rebuilds invalid entries. Both paths resolve module names, materialize
all function results and count visits, hits, shifted positions and bytes.
The driver checks all counts, then reports elapsed nanoseconds for the
four revisions. Compilation, parsing and transcript printing are outside
the interval. This is a small shared-host sample, with no speed threshold.

## Ownership controls

`--part controls` runs six mistakes with passing twins. Add `--case child`
to isolate the reference held over removal. Other case names are `discard`,
`mutate`, `overlap`, `twice` and `join`. Both languages must reject a
borrow outliving its text, a write under a live scope, a child borrow
across removal, overlapping exclusive slices and a second move of an
edit vector. The twins copy the spelling, finish reading first, split
disjoint ranges or supply a fresh list. A valvalia worker answer also
requires one explicit join. Rust's scoped thread can instead join at
scope exit. These checks concern source ownership. The program checks
the Python grammar, lookup identities, tags and document bytes.
