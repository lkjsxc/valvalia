# Row Query

Run a read-only batch against stable, local exports. All SQL handling,
CSV decoding, planning and execution are in valvalia. The checker uses
Python's in-memory SQLite as a separate implementation.

## Run

From the repository root with a current valvalia compiler on PATH, run

```sh
export VALVALIA_COMPILER="$(command -v valvalia)"
p=examples/programs/rowquery
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
  --grant tables="$p/fixtures" --grant input --grant out --grant threads=2 < "$p/demo.tsv"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 38
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 38
```

The [demo](demo.tsv) queries [projects, runs and releases](fixtures/demo/schema).
The first project has three runs, two successful, using 23 seconds in all.
The left join emits five pairs for three projects. Two extra matches come
from the first project. The last project's unmatched row makes `COUNT(*)`
one, `COUNT(r.project)` zero and `SUM(r.seconds)` NULL. Two frames reuse a split hash plan with different labels and thresholds.
An anti-join finds the project without a release. The last frame shows
running totals of 5, 11 and 23 seconds for project 1, then 8 for project 2.

## Files and framing

Grant a read-only directory as `tables`. Each dataset is a child directory
with a UTF-8 file named `schema`. One line per table gives the table name
and one or more whitespace-separated `name:i64` or `name:text` declarations.
Use the declared case for the headerless `TableName.csv` filename.
Names are ASCII identifiers of 1–64 bytes starting with a letter or
underscore and continuing with letters, underscores or digits. Table names
and column names within one table must be unique ignoring ASCII case.

CSV records use LF or CRLF with optional final terminator. Double quotes
enclose a whole field. Double a quote within quoted text. Quoted fields
may contain commas and newlines. Only unquoted `\N` denotes NULL.
Both an empty text field and `""` denote empty text. Numeric fields must
parse as signed decimal i64. A zero-byte file has zero rows. For bare dataset names use stable
exports for a batch. Each request opens the schema and files afresh and
there is no cross-file snapshot during concurrent replacement.

Grant stdin as `input`, stdout as `out` and `threads=1` or `threads=2`.
Input is a UTF-8 batch terminated by EOF. Each line contains tab-separated
fields in this order.

1. Dataset name.
2. `scan` for one table, `nested` or `hash` for a join. Prefix the mode with
   `split-` to scan contiguous halves in parallel, merging in source order.
3. A single SQL statement, or `=` for the last successfully prepared plan.
4. Zero or more positional bindings, one field per `?` from left to right.

Each new preparation replaces the unnamed plan after binding and
type checks succeed. Reuse requires the same scan and join modes and exactly the same
ordered table and column names and types. Row counts and contents can
change. The input budget applies to each load independently. Each execution
rebuilds scans, hash buckets and group state.

A typed value is `n` for NULL, `i` followed by a signed decimal integer,
or `t` followed by text. Text escapes are `\\`, `\t`, `\r` and `\n`.
Comparison parameters take their type from the other operand. A projected
parameter takes its type from its first non-NULL binding at prepare time.
A known type accepts a NULL binding on reuse. No type can be inferred
for `? IS NULL`, `? = ?`, `? = NULL` or a projected NULL at preparation.

Output uses tab-separated records. A successful frame starts with `C`
and the column names, followed by one `R` per row of typed values and
an `E` record of key/value fields. The [explanation](explain.vva)
reports scan strategy, join algorithm and kind, reduction, effective
sort key count, reuse flag, left and right input counts, unmatched left
rows and extra pairs beyond the first per matched left row. `joined` is
the input to WHERE, `kept` its true rows, `groups` the pre-HAVING group
count (zero without reduction), `visible` the pre-LIMIT count and `emitted`
the result count. A split scan with fewer than two input rows uses a
single range. A refusal replaces the whole frame with `!`, operation
and zero-based position. Positions are byte offsets in SQL or CSV,
schema line numbers, table or parameter ordinals, or counts at a limit.
A batch read or decoding failure replaces the whole batch with one error.

## Core SELECT syntax

```text
query     = SELECT [DISTINCT] item {, item} FROM table [join [join]] [WHERE expr]
            [GROUP BY column [, column]] [HAVING test]
            [ORDER BY key [ASC|DESC] {, key [ASC|DESC]}] [LIMIT uint [OFFSET uint]] [;]
item      = (column | aggregate | ?) [AS name]
table     = name [[AS] name]
join      = [INNER|LEFT] JOIN table ON column = column
column    = [name .] name
aggregate = COUNT(*) | COUNT(DISTINCT column) | (COUNT|SUM|MIN|MAX) (column)
expr      = term {OR term}
term      = factor {AND factor}
factor    = NOT factor | (expr) | operand (op operand | IS [NOT] NULL)
operand   = column | literal | ?
literal   = signed-decimal | single-quoted-text | NULL
op        = = | <> | != | < | <= | > | >=
key       = column | output-name
test      = (key | aggregate) (op (literal | ?) | IS [NOT] NULL)
```

See also [two SELECT arms](#union-all), [window expressions](#running-totals)
and [rank qualification](#partitioned-top-k-with-ties).
Keywords and identifiers ignore ASCII case. Use unquoted identifiers
outside the reserved words in [tokens.vva](tokens.vva). Double single
quotes inside strings. Use parameters for embedded line breaks and tabs.
Table aliases hide original names. Column references must resolve uniquely.
ON requires one column from each side with the same type. NULL never
matches, including another NULL. Only true predicates survive WHERE and
HAVING. Ordering is stable with binary UTF-8 text order and NULL first
ascending. Output names take precedence in ORDER BY and HAVING, with
the first output selected for duplicate names. Use distinct aliases to
avoid conflicts with input names. HAVING requires grouping or a selected
aggregate. Projected fields and sort keys in a reduction must be grouping
columns, aggregates or constant bindings. HAVING excludes parameter aliases.

NULLs form one grouping key. Aggregates except `COUNT(*)` skip NULL.
An empty ungrouped aggregate has one row before HAVING, counts of zero
and other values NULL. SUM requires i64 and checks each addition in
input order. Other syntax such as arithmetic, subqueries, quoted names,
comments, a third join and coercions is outside this subset.

## Bounds and checks

Up to four tables of eight columns and 128 rows each, 4,096 schema bytes,
65,536 bytes per CSV and 65,536 bytes per input batch. Each SQL statement
has at most 4,096 bytes, 256 tokens, 16 nested NOT/parenthesis levels,
16 projected items and 16 bindings. LIMIT is 0–4,096. The default intermediate
row limit is 4,096 **before** filtering or LIMIT. Aggregate text storage
and encoded row output each have a 1 MiB guard. The latter is checked
after encoding each field, before appending the explanation. Host heap,
stack and I/O limits still apply.

[check.py](check.py) accepts cumulative stages 1–38. It generates CSV and
SQLite tables separately from typed fixtures, checks typed sequences
for total orders and multisets otherwise, and tests stable ties against
original ordinals. It computes selected explanations with Python loops
and checks a temporary hash-join mutation for the exact spurious NULL
match. Each run uses a private directory under `target/` and freshly
emitted IR. Each checker subprocess has a 900-second deadline.

[authority.vva](authority.vva) and a temporary write-enabled twin check
the generic authority ceiling. [views.vva](views.vva) uses the real
projection and aggregation code with two and three table borrows and a shorter
binding. After the plan and bindings drop, the test compares table views
and owned sums from serial and split scans. Parallel arms run concrete
scanners. Captured comparisons run after merging. The language checks
cover authority and borrow origins. SQLite independently checks query
semantics.

## Larger exports

Prefix a mode with `large-` (before `split-`) to allow 512 rows and
131,072 bytes per CSV. Both budgets use the same [reader](csv.vva).
Each 4,096-byte read feeds a pending record. A record can occupy the
whole file allowance. Completed typed rows stay resident. File byte
offsets include delimiters and quote escapes. The default intermediate limit
remains 4,096 per join. See [partitioned joins](#partitioned-hash-join) for larger results. Stage 5 checks the small and large boundaries
and [every split](splits.vva) of one UTF-8 example.

## Two join steps

Specify one algorithm per join, e.g. `large-split-nested+hash`. Each ON
sees only the current prefix and its new relation. The plan extends the
prefix in source order. Missing LEFT matches contribute one row of NULLs.
The regular right, unmatched and extra counters describe the first step.
For two joins, `first` counts its output, `third` the last input, and
`unmatched2` and `extra2` the second step. The final count is `joined`.
The generic projection takes three independent table origins. The view
check holds them and an owned sum across plan, binding and sort buffer
destruction, releases them and opens the dataset again.

## Distinct values

SELECT DISTINCT retains the first row for each tuple before sorting.
NULLs compare equal for this operation. COUNT(DISTINCT column) skips NULL.
For count-only reductions a split plan builds two partial group tables
over contiguous filtered ranges. Merge combines value sets and adds
ordinary counts. SUM and text extrema keep a single ordered fold for
overflow and byte accounting. Both plans use the same split scan when
requested. Scan ranges and pairs of spill runs use `par`. The Threads grant allows
scheduling up to its width, without measuring overlap.

## Anonymous runs

For a bounded sort run use the [spill entry](spill.vva). Its first decimal
argument is the run size (1–128 rows). OFFSET, like LIMIT, is 0–4,096.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/spill.vva" --engine native \
  --grant tables="$p/fixtures" --grant input --grant out --grant threads=1 \
  --grant scratch --grant options -- 2 < "$p/demo.tsv"
```

The input and projected views remain resident. For ordered relations
larger than the run size the sorter writes stable source ordinals to one
anonymous file (two bytes each), validates its length before returning
any page and merges two heads at a time. OFFSET and LIMIT apply to this
merged order. A page holds at most 4,096 indices. Each temporary file closes on
return, including early termination and errors. The explanation includes
`runs` and `bytes` when the sort writes a file. The regular entry has
no temporary storage grant.

## Generation selection and plan names

Use `@catalog` as the dataset to read one identifier with optional final
LF from `catalog/CURRENT` and open that immutable child directory.
Publish completed children before atomically replacing CURRENT. Keep
old generations intact during readers' lifetimes. The explanation gives
`generation=catalog/id`. This protocol relies on the publisher preserving
child contents. A bare dataset still reads a stable export.

Use `:name SELECT ...` in the SQL field to install and execute a named
plan, then `:name` to execute it with fresh bindings. Names are case
sensitive identifiers. Three named slots are separate from the unnamed
plan. Successful installation replaces the same name or evicts the oldest
installation when full. Hits leave insertion order unchanged. Named frames
include `statement=name`. Every use checks schema and mode, then parameter
types. All table views, group states and indexes expire after one frame.

## Workbook input

Prefix a schema line with `@dump ` to read `TableName.dump` instead
of CSV. Use exactly the 16 records returned by Recalc's `DUMP,A1:D4`
for the inventory workbook. The [adapter](workbook.vva) requires the
Item, Qty, Price, Cost headers and text, i64, i64, i64 declarations.
Three data rows include Total. Blank B becomes NULL, T keeps literal
empty text and backslashes, N parses i64 and E rejects the entire input.
Coordinate and cell errors give zero-based record ordinals. See the
[example schema](fixtures/book/schema) and [DUMP](fixtures/book/Stock.dump).

Stage 10 needs Git object `387024f390a4d8db54e01feae050a144301a8780`
locally and tar. The [peer check](peer.py) extracts that Recalc program
with LICENSE and NOTICE under target, runs its demo on the selected
engine with only input and out grants, and sends price, undo, empty text
and error edits. The demo joins the initial dump to independent vendor
and release exports. The bolt costs 14 with two distinct versions,
then 22 after editing its price, then 14 after undo.

## UNION ALL

Two SELECT arms can share a mode and dataset with `UNION ALL` between
them. The compound form excludes ORDER BY and LIMIT. Each position must
match in declared type, including on empty tables. Names come from the
first arm. Bindings run left to right across both arms. The result keeps
duplicates in arm order and rejects a combined count above 256 before
publication. The explanation describes the first arm's operators,
`union_rows` gives the second arm's contribution, and `visible` and
`emitted` count the compound result.

## External grouping

The spill entry also sorts the filtered ordinals by grouping keys
when there are more rows than the run size and measures use counts or SUM.
Group keys compare in binary order, with NULLs equal. The merge keeps
distinct sets for one group at a time, releases them at each boundary
and orders completed groups by their first input ordinal before HAVING.
`group_runs` and `group_bytes` account separately for that file.
Output groups, the largest group's distinct keys, input rows and up to two
merge heads remain resident. A run size bounds the sort buffer only.
MIN and MAX retain their ordered in-memory reductions.

The cumulative check also reruns a named three-table reconciliation over
two generations. Each has 160 facts in a file above 65,536 bytes. Each
join result has 224 rows, grouped using seven runs of 32 ordinals (448
bytes written). The number of distinct versions changes from five to six
in all five teams. The counts of non-NULL matches stay the same.

## Stable pages

Use `@catalog` and prefix the mode with `page-` before any other prefix.
Specify ORDER BY and a positive LIMIT with zero OFFSET on a single SELECT.
When more rows remain the explanation includes `next=+...`. Append the
entire value beginning with `+` as one final tab-separated field on the
same request. Each page recomputes the query. Equal sort keys resume by
first-seen ordinal, including groups assembled across runs. See
[the two requests](pages.tsv) with the same grants as the demo.

Tokens contain the visible ordinal and length-prefixed generation, mode,
statement name, SQL and canonical typed values. Treat them as readable
data. They provide no authentication. A different binding gives `stale`,
a malformed or out-of-range position gives `cursor`, and unsupported page
requests give `page`. Bindings over 16,384 bytes give `binding`. The batch
limit still applies. Never reuse a generation name for changed contents.

## Aggregate and predicate contracts

[Aggregate](aggregate.vva) declares a pure transition with associated
state and output types. Count uses i64 and SUM uses an optional i64.
The ordinal tie break keeps each group's additions in input order.
Overflow anywhere in the reduction rejects the entire reply, including
pages that would omit the overflowing group. The [fold control](fold.vva)
checks a pure transition beside an indirect stream write.

The distinct projection filters out constant arguments and maps slots to
borrowed cells. It retains first occurrences using a local set and owned
decisions. The view witness keeps columns across a second projection and
deduplication. Stage 15 checks duplicate text across runs, empty strings,
NULL column values and missing LEFT matches.

On cache hits Row Query pins the selected generation and validates its
schema, mode and parameter types before opening any table. It replaces
the plan's bound comparison closures for each request, including NULLs
and both UNION arms. A cached predicate owns its arguments until the next
binding or eviction. No data rows survive in the cache.

## Pairwise merging

Two concrete sort arms each produce at most one run of ordinals. A final
unpaired run uses a single call. The comparator orders equal keys by input
ordinal. Adjacent pairs merge through successive anonymous files until
one pair remains. At most two files, two active heads and one output
buffer of run size are needed during a pass. The final merge streams
into grouping or paging. `bytes` and `group_bytes` count initial writes.
`merge_bytes` adds the bytes rewritten in all intermediate passes.
Thread grants allow scheduling and do not establish physical overlap.

## Partitioned hash join

Give the spill entry two additional arguments after run size to select
one hash join per SELECT. They bound intermediate rows (1–8192) and
join spill bytes (1–16384) per arm. For example, `-- 3 4100 8200` allows
4,100 pairs before filtering. Invalid limits give `join_budget`. Exceeding
either gives `join_rows` or `join_bytes` even under LIMIT 0. Omitting
both keeps the ordinary 4,096-row guard. Page size remains at most 4,096.

The [join](partition.vva) builds one of eight right-side indexes at a
time, writes two bytes per pair including misses to one anonymous file,
and restores left order from segment offsets. The largest partition may
hold every right row. One segment holds at most 512 right ordinals.
The file closes before grouping and sorting. Inputs, offsets and restored
pairs remain in memory. Sort budgets are independent of the join file.

## Running totals

Use one named [window](window.vva) after WHERE and before the outer
ORDER BY. Apply OVER w to ROW_NUMBER(), RANK(), COUNT(*), COUNT(column)
or SUM(integer_column). Specify one partition column, at least one sort
column and a ROWS frame with an unbounded or numeric preceding bound.

```sql
select project,seconds,row_number() over w as rn,sum(seconds) over w as elapsed
from runs window w as (partition by project order by seconds,status
rows between unbounded preceding and current row) order by project,rn
```

Ties use input ordinal. SUM is NULL until a non-NULL value appears.
Overflow rejects the whole result before LIMIT. GROUP BY, HAVING and
ordinary aggregates cannot share this SELECT. The spill entry reports
`window_runs` and `window_bytes` for initial writes. The memory entry
sorts ordinals in memory. Spill streams the final window merge. Both keep
one result cell per row per distinct measure.

## Cooperating publishers

Run [publish.vva](publish.vva) with `--grant read=PATH --grant catalog=PATH
--grant options --grant input --grant out -- OLD NEW`, granting the same
private catalog twice. Supply immutable, already synced children. The
publisher decodes all three tables with large limits before writing
`ready`. Send one `+` byte to proceed. Under an advisory writer lock it
rechecks CURRENT and rejects a stale OLD, then writes and syncs a new
selector, replaces CURRENT atomically and syncs the directory. A final
sync failure gives `uncertain`. Inspect CURRENT before retrying. All
writers must use the same lock inode and unique generation names. Keep
old children until readers finish. The [race check](race.py) parks two
publishers and a [reader](hold.vva) holding all three old tables.

## Materialized pages

Use a private, initially empty directory on a filesystem with advisory
locks, atomic same-directory rename and durable file and directory fsync.
The [material entry](material.vva) takes one ordered SELECT against
a generation. Pass action, page size (1–4096), catalog/id and the exact
tab-separated request (at most 16,384 bytes) as arguments. For example,
from the repository root after defining `p` and `VALVALIA_COMPILER` above,

```sh
mkdir -p target
store=$(mktemp -d target/pages.XXXXXXXX)
line=$(printf '@ranks\tscan\tselect team,v from T order by v')
for action in build next next next; do
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/material.vva" --engine native \
    --grant tables="$p/fixtures" --grant store="$store" --grant threads=1 \
    --grant input --grant out --grant options -- "$action" 2 ranks/tie "$line"
done
```

Build replaces the previous export. Each next invocation validates the
index, binding, whole run length and checksum before committing the new
offset and returning C, R and E records. E gives emitted, offset and total.
An empty page marks exhaustion. A mismatched request gives `stale`.
Missing or damaged data gives an error instead of a page. Checksums
detect accidental damage and provide no protection against a malicious
writer. The sorted result and its encoded copy fit in memory under the
ordinary limits. This entry uses the in-memory sorter.

The [journal](journal.vva) syncs the inactive run and directory before
syncing a new index and renaming it over INDEX. It syncs the directory
again before deleting the older run. A successful build or page commit removes stale
files. If the last sync fails the state is uncertain. Reopen and check
the stored offset. Loss of a reply after commit can advance the cursor
without delivery. The [recovery test](recovery.py) uses the gated build
action, continuing with one + byte per barrier or killing the process.
It separately models losing unsynced bytes and directory entries.
A rename before directory sync can recover the old or new index. These tests do
not reproduce a physical power outage.

## Workbook reconciliation

Replace `@dump` with `@audit` to require two complete item rows with
Cost equal to Qty times Price and a Total row with blank Qty and Price.
The final cost must equal the sum of the item costs. Checked i64
arithmetic or equality failure gives `audit` at the DUMP record ordinal.
The [integration check](audit.py) reuses three named statements over the
real initial, edited and undone Recalc exports. It checks both grouped
and windowed joins and a page against three independent SQLite loads.

## Partitioned top-k with ties

Follow WINDOW with `QUALIFY RANK() OVER w <= 2` to keep the first two
positions of each partition and every row tied at that boundary. Use
1–4096, otherwise `top_k` is returned. All window sort keys participate
in ties. Ordinal breaks ties for ROW_NUMBER and running totals only.
Qualification follows window calculation, before DISTINCT, outer sorting
and paging. Even a discarded row can overflow SUM. The rank calculation
uses the previous row and one selection flag per intermediate row.

## Retired generations

After a completed material build, `status` validates the stored result
and returns its header and counters with zero rows, without advancing.
Use `next-20` to read only when the persisted offset is exactly 20.
An offset mismatch gives `offset` with the current position. All three
read actions use the original generation and exact request arguments.
They require the tables grant but do not reopen the export. A completed
run therefore remains readable after retiring the immutable input.
Stage 24 replaces CURRENT and removes the original child after the first
20 rows, then resumes through row 161 and checks exhaustion.

## Focused checks

Replace `--through N` with `--stage N` for one checkpoint and three
fixed single-table cases. IDs 1.1, 1.17 and 1.22 check ordered data,
LIMIT 0 and an unknown column. Checkpoint 25 verifies the case inventory
and proves dropping 1.17 fails accounting. An ID counts one checked
frame, a width-two repeat or one named control batch. The cumulative
check through 24 includes 362 frame IDs and 23 control batches. Through
38 adds 14 control batches for a total of 399 IDs.

For explicit delivery, use `build fetch-0 fetch-0 ack-0 fetch-2 ack-2`
in the material example. Fetch commits a pending marker with the same
starting offset. Retry with the same start for byte-identical delivery.
After consuming the page, acknowledge its start. The reply gives the new
offset. Check status after a lost acknowledgement. A stale offset,
unissued acknowledgement or ordinary next while pending fails. Empty
fetches need no acknowledgement. One cooperating consumer owns a store
until replacement. A build discards pending delivery. Checkpoint 26 kills
the acknowledging process before rename and after directory sync.

## Bounded windows

Replace `unbounded` by 0–4096 in the running totals query. The spill
entry feeds final merge ordinals directly to the window. It reports
`frame_peak` for the active frame including the current row. Input rows,
output cells for arbitrary outer ordering and sort buffers remain resident.
Bounded SUM replays at most width + 1 values in stable order with checked
i64 arithmetic. A larger width returns `preceding`. Checkpoint 27 compares
a page cut with a partition change on singleton runs.

DISTINCT stores borrowed keys in a local set and moves winning rows
directly into a stable prefix. The loop avoids capturing a mutable set
of borrowed fields in a retain closure. Checkpoint 28 compares equal
text from distinct CSV rows and reversed projection order.

Checkpoint 29 exports Recalc at
`15a15e41f2829a5024db428431e69d962dea0696` with LICENSE and NOTICE via
git archive. The [adapter](contributions.vva) runs only there. It reads
the generated numeric DUMP fixture through Recalc CSV and address code.
SQL positions and workbook contributions both use [Frame](frame.vva)
with an associated partition key. Run `--stage 29` with that commit
locally available to reproduce both consumers and the byte comparison.

Each prepared window stores a returned partition predicate capturing
the bound column slot. NULL keys share a partition. Checkpoint 30
alternates two named plans with distinct slots over the same rows.

The external page reader stores a lazy merge iterator owning the final
file and cursors. Within an invocation it suspends after skipping the
prefix and resumes before collecting the page. Separate requests
recreate the runs. Checkpoint 31 cuts between equal keys in two runs.

Checkpoint 32 checks late CSV and spill errors after LIMIT 1. Page
mode adds zero-based run and ordinal fields for record failures and
invalid spill ordinals. CSV run means table index, spill run means
the first source ordinal covered by that run. The ordinal is relative
to the run. The external reader drains the remaining heads before it
publishes a page. Failure produces only the error record.

## Frozen range evaluation

[The range entry](ranges.vva) takes `--grant tables=PATH --grant out
--grant threads=2`. Grant a single-table dataset with three i64 columns
in ascending partition then score order, NULL first. The third column
contributes to a 63-preceding sum. At most 512 rows are admitted. Each
line gives rank and sum in input order. Bad input, table count or order
and the first overflow fail before any output rows. Checkpoint 33 checks
both widths against SQLite and observes the native child via Linux procfs.

[Page](cursor.vva) seals the position with its generation and query
binding. Checkpoint 34 tries to overwrite and construct it from the
session exporter. Replacing CURRENT makes even a well-formed old token
stale. Sealing protects checked callers. Wire tokens remain unauthenticated.

The [frame width](span.vva) operation requires ordered endpoints and
ensures the length excludes the end. Checkpoint 35 exercises an empty
span, reversed endpoints and an inclusive-end implementation. Unsorted
input returns an ordinary order error before the parallel call.

Checkpoint 36 projects `rank() over w`. Ties compare only the window
keys. Stable input position orders peers for ROWS and output. The
fixture cuts three times inside one rank across three external runs,
including NULL contributions and the final short page.

## A reader across replacement

Use the material entry's `hold` action with the original size, generation
and query. It captures the descriptor and index under the store lock,
releases the lock and writes `held` followed by LF. Send one `+` byte
on stdin to read that page without advancing the store. The returned
offset is the captured starting position. Checkpoint 37 builds a new
export in another process and unlinks the old run before allowing the
read. New opens at the same offset require the new binding. This assumes
Unix open-file lifetime and a cooperative private store with immutable
runs, distinct generation names and local locking.

## Count a moving frame

[The bounded example](bounded.tsv) counts rows and sums seconds over
the current row and one predecessor. Project 1 yields counts 1, 2, 2
and totals 5, 11, 18. Project 2 starts with count 1 and total 8.
COUNT(column) skips NULL, including after eviction. COUNT(*) counts
every row. Checkpoint 38 compares both with SQLite, including zero
preceding, empty text and a partition with a NULL key.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/spill.vva" --engine native \
  --grant tables="$p/fixtures" --grant input --grant out --grant threads=1 \
  --grant scratch --grant options -- 2 < "$p/bounded.tsv"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --stage 38
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --stage 38
```
