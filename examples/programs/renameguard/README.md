# Rename Guard

Preview simultaneous renames in a small Python file. Select a binding
at any declaration or use. The file and the command script are data.
The program never executes the Python or writes a file.

From the repository root, set `VALVALIA_COMPILER` to the absolute compiler
path with its matching library alongside. Try the capture example.

```sh
p=examples/programs/renameguard
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store \
    --library-dir "$(dirname "$VALVALIA_COMPILER")/library" --engine native \
    --grant args --grant files="$p/fixtures" --grant out --grant threads=2 \
    -- capture.py capture.cmd
```

```text
request 1 0 1
conflict 16 4 16 y 1 11/5/0 7 11/5
end
```

The proposed rename from `x` to `y` changes the unedited read at line 4,
column 16. In the original, the search leaves `inner` (11) and `outer` (5)
and finds the module binding (1). The proposed search stops at `outer`'s
parameter (7). Use `tour.cmd` in place of `capture.cmd` to see the two
declarations, try a safe longer name, apply it and undo it.

## Documents and syntax

Give one to 64 source and script path pairs relative to the read-only grant.
Both files use printable ASCII and LF. Each nonempty script line is one
command. Offsets and ordinals use decimal digits. Commands are lowercase.
Empty lines are ignored. `tokens` lists number, byte start and
exclusive end, line, column, nesting depth and spelling. Bytes and depth start
at zero, other counts at one. `export` writes a length line, the exact bytes
and a framing newline. Each transcript ends with `end`.

Source comments start with #. Indent code with
four spaces per level. Names start with a lowercase ASCII letter followed by
lowercase letters, decimal digits or underscores. No Python keywords as names.
Decimal integers have no leading zero except 0 itself.
Limits per pair are 8192 source bytes, 16384 script bytes, 1024 tokens,
16 indentation levels, 128 nonempty commands and 1 MiB of answer text
before the final end marker. A script or output limit failure replaces
the transcript for that pair with an error.

One statement header or assignment per line. A module contains assignments
and functions. A function has distinct plain parameters and at least one
statement, including nested functions or `return expression`. An assignment
has one name on the left. Use decimal integers, names, parentheses, addition
and calls by name with positional arguments. No trailing commas. Nest
expressions at most 16 levels. Syntax errors give the first unexpected token
or the position after the last token on an incomplete line.

## Inspect and edit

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
`explain` gives every conflict in original order for that request, followed
by the old and proposed occurrence and the first binding in each version
(or `owner external`). A new preview or document change clears it.

More `OFFSET TARGET` pairs on the same line select distinct bindings in
the original document. Substitutions are simultaneous. Two bindings can
swap names even if either substitution alone would merge them.

Every preview starts with `request DOCUMENT REVISION REQUEST`.
`apply DOCUMENT REVISION REQUEST` requires the latest successful preview,
the same source and exactly that label. Another preview cancels it, even
on rejection. `undo` restores the previous bytes at a fresh revision.
`reopen` keeps the current bytes in a new document and clears history.
`state` shows the document and revision (initially 1 and 0). Requests
start at one and keep increasing for the input pair. `review` shows the pending tag, tokens,
names and proposed bytes without applying the preview. It prints
`no preview` when there is no proposal to apply.

## Changes and cache checks

`audit` parses the open and pending versions again. It verifies summary
contents including misses, compares the original bytes outside every edit
and walks the borrowed scope tree from the top down to check identities
and paths independently of the resolver's upward walk. Its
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

## Run the checks

Use Python 3.11 or newer and a recent Rust compiler. The Rust comparison
accepts trusted fixture paths. It has a separate lexer, parser and lookup
walk. The Python oracle uses `tokenize`, `ast` and `symtable` without
running the source. It checks complete transcripts against expected files,
including all single renames over a, b, c and pair swaps in generated
nested examples. The driver checks both input files after each session.

```sh
mkdir -p target
rustc --edition 2021 -O "$p/reference.rs" -o target/rename-rust
for engine in interpreter native rust; do
    python3 -B "$p/check.py" "$engine" --through 13
done
python3 -B "$p/sample.py"
```

Select a cumulative stage with `--through N` for N from 1 through 13.
For a smaller run, add `--part cases`, `--part speed` (11 onward),
`--part controls` (12 onward) or `--part threads` (13). To check the
edited-only mistake precisely, run the same oracle on both scratch copies.

```sh
for engine in interpreter native; do
    python3 -B "$p/mutant.py" "$engine" correct
    python3 -B "$p/mutant.py" "$engine" edited
done
```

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

## Scheduling and reply checks

The editor requires `args`, read-only `files=DIR`, `out` and `threads=N`.
The owner handles I/O. Two logical slots alternate top-level functions
in source order. The accepted cache holds their summaries in that same
order across calls. `slots` reports document, revision, applied request
(zero for other kinds of revision) and the two function counts. A slot
can have no work in one revision and receive a function in the next.

`schedule pair` (default) calls `std::task::update` with the old snapshot,
the proposed tree and the accepted assignments. Both jobs read the same
data. The library joins once and gives the owner two owned batches in
argument order. `schedule reverse` examines them in the opposite order
after joining. `schedule serial` uses the same worker functions in sequence.
Rust uses scoped threads for the paired schedules.

The owner checks the document, revision, fresh request and prior applied
request, distinct slots, coverage, statement spans, function source,
cache hits, entries, dependency list and every conflict. It merges the
two ordered conflict lists with module changes by original token number.
Only `apply` publishes the complete accepted proposal. An invalid or
conflicting reply leaves the accepted summaries unchanged.

For tests, `inject stale` substitutes an actual slot-zero result retained
from a conflicting request at the next dispatch. `inject duplicate`
copies the other slot number. `inject content` appends a spurious
conflict. `inject route` changes a lookup path and `inject dependency`
drops a module dependency. The latter two need a suitable entry in
slot zero. The next dispatch consumes the fault.

`--part threads` runs all schedules and checks cold results after every
script action. The valvalia runs use grants 1, 2 and 4. Select one with
`--width 2`. On Linux, `sample.py` traces the two calls following `par`
in emitted valvalia IR to the workers. It builds a native executable per
grant, checks its repeated transcript and samples `/proc/PID/task`.
The grant, two logical slots and observed peak are distinct. A directory
scan can span thread starts and exits.

### Ordering with other scheduling models

These are design notes. The pinned library provides none of the three
interfaces below.

* A phase would group messages by producer in input order, preserving
  send order per producer. Keep the request and slot on each piece,
  reconstruct each ordered batch, then merge by original token number.
* A pool could have changed worker state before the owner rejected a
  stale answer. Keep the accepted cache with the owner. Stage only tagged
  proposals in each worker. Shut down once and retrieve the slots in
  order, including any uncommitted proposals still there. Discard them
  unless the program has validated and accepted that exact request.
* A stream would deliver a single step in slot order. Buffer each slot's
  pieces until the request is complete, then perform the same merge.
  `Some(empty batch)` is an idle contribution for that step. `None`
  retires the producer for the rest of the stream.
