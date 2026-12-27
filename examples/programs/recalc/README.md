# Recalc

Recalc reads a UTF-8 command stream and writes records to stdout. The
[inventory demo](demo.txt) multiplies quantities by prices and totals the
cost column. The [revision demo](fixtures/revise.txt) changes a price, traces
the new total across sheets, undoes and redoes the change and saves the result.

## Run

From the repository root, set `VALVALIA_COMPILER` to a built valvalia
executable. A compiler with the embedded library is sufficient.
The program uses `input` (Stdin), `out` (Stdout), a private `root` (Directory) and `threads` (Threads).

```sh
p=examples/programs/recalc
mkdir -p target
state=$(mktemp -d target/recalc-demo.XXXXXXXX)
"$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter --grant input --grant out --grant root="$state" --grant threads=2 < "$p/demo.txt"
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant root="$state" --grant threads=2 < "$p/fixtures/revise.txt"
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 42
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 42
```

## Records and cells

Each command and each body row is one CSV record. Use LF or CRLF, with no
embedded line breaks. A field containing a comma or double quote needs
surrounding double quotes. Double an internal quote. Preserve all spaces
outside formulas. A quote must start a field and its closing quote must
immediately precede a comma or the end of the record. CSV quoting is
independent of cell type.

An empty field clears the cell. A sequence of decimal digits, optionally
preceded by a minus sign, is an integer. A leading `=` starts a formula.
Everything else is text. A single leading apostrophe forces text and is
removed on display, so `'001`, `'=A1`, and `'` give text values `001`,
`=A1`, and the empty string. Use DUMP to distinguish empty text from a blank.

The initial sheets are STOCK and PLAN. Each sheet spans A1 through
AZ1000000. Commands default to the first sheet, which prints without its prefix. References inside a formula
default to the containing sheet. In a rectangle the second endpoint inherits
the first endpoint's sheet. Use inclusive top-left to bottom-right rectangles
on one sheet. A single address is a one-cell rectangle for commands.

## Requests

Start with an empty workbook at revision zero. Successful edits return
`OK,revision` with the new revision. Substitute the current revision for
`v` in the table. Errors start with `ERR` and preserve the previous state,
including history and VISITS. File publication errors have the additional
semantics described below. A stale write returns `ERR,VERSION,current`.

| Input | Result |
| --- | --- |
| `IMPORT,n` | Consume n CSV rows into STOCK, clear PLAN and reset history and revision. |
| `SPARSE,n` | Reset from n lines starting with `SHEETS,STOCK,PLAN,DEPOT`, then canonical occupied rows in SAVE order. Sheet labels are distinct uppercase ASCII words of 1–16 letters. |
| `STATS` | Report sheets, occupied slots, raw field bytes, direct edges and distinct reverse keys. These count live data, excluding allocated slack and history. |
| `SET,v,B2,7` | Set B2. Use an empty last field to clear it. |
| `BATCH,v,n` | Consume n records of the form `address,field` as one edit. Repeated destinations are errors, including aliases. |
| `COPY,v,A1:B2,PLAN!C3` | Freeze the entire source and paste with the given top-left destination, including blanks. |
| `UNDO,v` or `REDO,v` | Restore one whole edit as a new revision. A new edit after undo discards redo history. |
| `DUMP,A1:D4` | Emit `address,tag,value` per cell in row order. Tags N, T, B and E mean number, text, blank and error. |
| `CSV,PLAN!A1:B2` | Emit just the displayed rectangle with minimal CSV quoting and LF. A single empty field prints as `""`. |
| `DEPS,B1` | List direct precedents, including empty cells and every range member, once each. |
| `USERS,A1` | List transitive dependants excluding A1. |
| `PATH,PLAN!B1,A2` | Follow direct precedents to A2 by a shortest path. Break ties in sheet and row order. |
| `CYCLES` | Emit `CYCLES,n` followed by n `GROUP` records for cyclic components, including self references. |
| `VISITS` | List the last recalculated cells including erased roots. |
| `VERIFY` | Audit live roots, edge pairs, cycle labels and duplicate visits. Return OK and the unchanged revision on success. |
| `SAVE` | Emit one portable WORKBOOK frame. |

Lists begin with the command name, followed by addresses in sheet and row
order (path order for PATH). An empty list consists of the command name
alone. CSV and DUMP have exactly the requested dimensions, with no header.
Offsets in token and parse errors count UTF-8 bytes from zero in the decoded
field, including `=`. CSV errors use byte offsets in the row. Batch and load
record numbers start at one. A rejected frame consumes the declared rows.
An invalid count, wrong header arity or truncated body ends the script with
`ERR,FRAME`. An unparseable command record produces `ERR,CSV`.

## Calculation

Names are uppercase. Space and tab separate formula tokens. Parentheses
group expressions. Unary minus binds more tightly than multiplication and
division, which bind more tightly than addition and subtraction. Binary
operators associate left to right. The literal `-9223372036854775808`
is valid. Arithmetic checks every signed 64-bit operation and division
truncates toward zero. CLAMP takes one expression and restricts its value
to 0 through 100. SUM, MIN and MAX take one rectangle, for example
`=SUM(STOCK!C2:C4)`.

Evaluate both operands left to right. The first operand error wins.
Ranges fold in row order and stop on the first error. References coerce
blanks to zero and text to `#TYPE`. Division by zero returns `#DIV0`.
An unrepresentable integer or calculation returns `#OVERFLOW`. Members of
a cyclic component receive `#CYCLE`. Reading an error produces `#DEP`.
Malformed expressions reject the whole request.

On copy, A1 shifts on both axes, $A1 fixes its column, A$1 fixes its row,
and $A$1 fixes both. Explicit sheet names stay fixed. An endpoint shifted
outside the sheet becomes the permanent token `#REF!`, which evaluates to
`#REF`. A paste rectangle outside the sheet rejects the edit.

## Saving and reopening

SAVE writes `WORKBOOK,1,n,checksum` followed by n nonempty
`address,original-field` records in canonical sheet and row order.
Custom sheets use version 3 and include the SHEETS line as the first
counted record. Checksum is the unsigned decimal Adler-32 of the body including each LF.
It detects accidental corruption. Loading still validates every field,
count, address and ordering rule. Send the frame itself as input followed
by any commands. A successful open returns `OK,0` and rebuilds the graph
and values in a new arena. Revisions, caches and undo history are local to
the session. A script may load several frames.

## Limits and checks

The workbook holds 320 populated cells across up to eight sheets.
An IMPORT accepts up to 512 rows of 52 fields. Rectangles hold at most
1,664 cells, the original full sheet. A cell holds up to 1,024 decoded bytes.
A formula allows 128 tokens and at most 24 recursive Pratt steps below the
outer expression. There are at most 128 edit revisions per import or open,
including undo and redo. One batch or paste changes 1 to 128 targets.
[Input](stream.vva) buffers a 4 KiB chunk, one request and one response.
Lines including any CR have a 110,000-byte limit. A frame allows 512 body
lines and 1 MiB excluding line endings. Exceeding these framing limits,
a read failure or invalid UTF-8 ends processing after earlier responses. A load or edit validation failure has no partial effects.

The [checker](check.py) uses Python's CSV writer, unbounded integers with
explicit range checks, expression trees, reachability and a fresh graph
after each generated edit. Seed 422030 fixes the trees and 24 random edits.
The cumulative stages cover calculation, incremental updates, copying and
tracing, persistence and revisions, sparse imports, structural edits,
conditional edges, named ranges, session replay, SQL export, lookup,
paired reports, change tracking and reconciliation. Seven states are saved and reopened
twice in fresh processes. Scratch sources and compiler-and-source keyed
valvalia IR go under `target/recalc`. Run checks sequentially.

The [borrowed row reader](views.vva) returns a vector of labelled rows
with nested field views. The checker modifies a disjoint sheet during
the loan and reshapes the source after the last use. A separate negative
control passes an identically typed handle issued by another workbook
through the generic [name lookup](names.vva), requiring E_BRAND.

The [last-member control](fixtures/last.txt) distinguishes a missed reverse
edge from bad arithmetic. Its direct reference follows A2 even in the broken
version. The harness also passes a foreign handle to the real expression
lookup and requires E_BRAND alongside a running same-owner twin.

## Implementation paths

- [CSV spans](csv.vva) flow through nested borrowed vectors and an iterator
  in [import](main.vva). [Token](tokens.vva) failures convert through
  `From` and `?` in the [parser](parser.vva).
- The [generic reader](reader.vva) serves the [live book](book.vva) and a
  [frozen copy](copying.vva). [Evaluation](evaluate.vva) calls a boxed
  closure with owned lower and upper limits. Frame handling, command evaluation and
  calculation declare empty authority ceilings. The stream loop owns I/O.
- [Transactions](transactions.vva) retain a predicate over affected IDs
  while replacing cells one sheet at a time. Retired arena
  handles are checked before and after insertion. The [dirty queue](dirty.vva)
  consumes borrowed reverse lists and also drives [precedent traversal](trace.vva).
  Starting at edited positions, the old reverse graph covers affected
  users before branch edges are selected again. [Tarjan traversal](schedule.vva)
  then schedules the changed components in prerequisite order.

## Structural edits

`INSERT,v,ROW,A2` inserts a blank row before row 2. Replace INSERT with
DELETE to remove that row, or ROW with COL to edit the anchor column.
References follow targets across sheets even with dollar signs. Ranges grow
or shrink between surviving endpoints. A deleted endpoint or a reference
pushed outside the grid becomes permanent `#REF!`. An occupied cell pushed
out refuses the transaction. VISITS starts from changed raw fields including
vacated positions. Undo and redo restore all spellings in one revision.
[Absolute row control](fixtures/absolute.txt) leaves the total at 7.

## Conditional calculation

Comparisons `=`, `<` and `>` bind below arithmetic and return 0 or 1.
`IF(test,yes,no)` evaluates one arm, choosing yes for nonzero numbers.
A failed test returns its error without selecting an arm.
`IFERROR(expr,fallback)` evaluates the fallback only on an error.
Quote CSV fields containing commas. Test inputs and only selected branch
inputs contribute edges. The scheduler repeats over the dirty region when
selection changes, including in cyclic groups. An active cycle still
takes precedence over its members' local arithmetic and fallback.

## Names

`NAME,v,*,QTY,STOCK!B2:B4` defines or rebinds a workbook name. Replace
`*` with a sheet label for a local override. In `=SUM(@QTY)`,
`=MIN(@QTY)` and `=MAX(@QTY)`, a local definition shadows the global
one on the formula's sheet, including after COPY. A target may be another
name such as `@OTHER`, resolved with the same precedence at every hop.
Use up to 32 bindings and uppercase words of 1–16 letters. Dangling names
give #REF. Cycles refuse the edit. Unqualified rectangles use sheet zero.

`UNNAME,v,*,QTY` deletes a definition. `RENAME,v,PLAN,ORDERS` preserves
sheet identity and rewrites explicit references. `NAMES` emits BIND records
in definition order, also stored after SHEETS in version 3. `ROWS,PLAN,QTY`
returns source labels and raw field spellings. PATH and USERS operate on
expanded cells. Changing the namespace or moving rows or columns with
names rebuilds the book, so VISITS lists every occupied cell.

## Durable sessions

Use a private Directory shared only by cooperating writers. `CHECKPOINT,v` overwrites `session`
with the current state. `RESUME,v` replaces the live book only when the
stored revision is v and every record replays. A session starts with
`SESSION,1,revision,bytes,checksum` and LF. The body contains a base SAVE
and successful edits in order, including undo and redo. The checksum covers
all body bytes using the SAVE algorithm. Exceeding 4 MiB disables checkpoint
until a reset. A new process recreates arena identities, edges and values.

Publication removes abandoned `session.next`, exclusively creates that
private file, writes and syncs it, renames over `session`, then syncs
the directory. A SYNC error means rename succeeded and durability is
uncertain. The tests inject returns on both sides of rename. The competing-writer checks below use separate processes.

## Inventory audit

Run [delivery.txt](fixtures/delivery.txt) with a fresh private directory.

```sh
state=$(mktemp -d target/inventory.XXXXXXXX)
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant root="$state" --grant threads=2 < "$p/fixtures/delivery.txt"
printf 'RESUME,6\nCSV,PLAN!A1:A2\nUNDO,6\nCSV,PLAN!A1:A2\n' |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter --grant input --grant out --grant root="$state" --grant threads=2
```

`AUDIT,before,A1:C4,sku:text,qty:i64,note:text` validates every cell
before writing headerless Inventory.csv and schema to a new directory.
Identifiers start with an ASCII letter followed by letters, digits or
underscores, at most 64 bytes total. The dataset name session is reserved.
Up to 128 rows, eight columns and 65,536 CSV bytes. Use one type per
column. Empty cells become unquoted `\N`, empty text becomes `""`, and
literal `\N` is quoted. Error cells and mismatched types refuse publication.
Publication syncs both files and the private .audit directory, then uses
rename_new and syncs the parent. An abandoned .audit blocks the next export.

The stage 10 check and later cumulative checks require the Git object for Row Query
`f0d4145a9baacc1a90f8d456ef95d53c929040bb`. It archives the peer with
LICENSE and NOTICE under target, runs split-scan using grants input, out,
tables pointing at the actual export parent and threads=1 then threads=2.
SQLite consumes separately constructed rows. Delivery raises the bolt
subtotal from 5 to 12, leaving nuts at 5.

## Exact lookup

`=LOOKUP(C1,A1:B128,FIRST)` builds an exact i64 index over the left
column of a two-column rectangle of up to 128 rows. FIRST and LAST
break ties in sheet order. UNIQUE returns #DUP on multiple hits. A
missing key gives #MISSING. Blank keys are skipped, text keys give
#TYPE, and error keys give #DEP. The matching right-hand cell uses
ordinary numeric reference rules. All keys and possible result cells
contribute to DEPS, USERS and PATH. The index lives for one evaluation.

Use `MATCHES,3,A1:B128` to inspect candidates for the integer key 3.
Each MATCH gives the key address, result address, type tag and displayed
value before numeric coercion, in row order. MATCHES gives the count.
FIRST and LAST use the corresponding rows. UNIQUE requires exactly one.
Text or errors in the key column reject the query before any rows print.
The trace leaves the full dependency set and revision unchanged.

## Independent recalculation

`REPORT,A1:B2,PLAN!A1:B2` requires disjoint rectangles closed under
active dependencies. Each REGION record gives the requested rectangle,
occupied cells, occupied cells in VISITS, error and numeric counts, then
a checked i64 sum of the numbers in dependency order. The first overflow
is permanent for the sum. Blanks and text do not contribute. The report
does not change cache or history.

[Region evaluation](report.vva) freezes checked formulas in prerequisite
order. Two concrete, host-free par arms evaluate into separate fresh value
maps. The live evaluator's boxed closure stays outside both arms. Grant
threads=1 for ordered execution or threads=2 to permit overlap. Both
widths are tested. Output does not establish concurrent execution.

## What changed

`CHANGES,PLAN!A1:A2` compares positions before and after the last successful
transaction. One CHANGE per difference gives address, old tag and value,
new tag and value, then three independent 0/1 flags for changed field
spelling, direct dependencies and displayed typed value. The final CHANGES
record reports revision, difference count and value-change count. An
equal-valued rebind can change only dependencies. Unchanged recalculations
remain visible in VISITS. A refusal preserves the report. A fresh import
or portable load has no differences. Session replay restores them.

## Checking declared totals

Use `SUBTOTAL,A1:C5` to group inventory rows by exact text SKU,
including empty text. Follow the key with an integer or blank quantity
and a text or blank note. The [grouping pass](reconcile.vva) adds
quantities in row order with checked i64 arithmetic. Each SUBTOTAL record
gives key, sum, row count, quantity count and note count in ascending key
order. A group with only blank quantities has a blank sum. An empty note
counts as text.

`RECONCILE,A1:C5,PLAN!D1:E2` compares the same groups with a table
of text keys and declared integer or blank sums. Both rectangles allow
up to 128 rows. MISMATCH, MISSING and EXTRA records give the key, actual
sum and declared sum. RECONCILE gives counts of matching and differing
keys. A blank declaration differs from a missing row. Invalid types,
duplicate declarations and overflow refuse the whole query.

After the delivery demo, run the following against the same directory.
The declaration of five bolts is stale. Six revisions are restored,
then the new declaration becomes revision seven in memory.

```sh
printf 'RESUME,6\nBATCH,6,4\nPLAN!D1,bolt\nPLAN!E1,5\nPLAN!D2,nut\nPLAN!E2,5\nRECONCILE,A1:C5,PLAN!D1:E2\n' |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant root="$state" --grant threads=1
```

## Delivery trace

Run [trail.txt](fixtures/trail.txt) with the grants above.
`TRAIL,A1:C3,PLAN!A1:B2` validates both tables like RECONCILE. Each
comparison includes even equal groups, followed by DELIVERY records in
source order and a DECLARED record where present. Each gives the key and
quantity addresses and the typed quantity. For lookups executed directly
in these quantities, SEARCH gives the numeric needle followed by the same
ordered candidates as MATCHES or FAILED for a bad key column. The last
record gives the workbook revision and group count.

## Typed ranges

`NAMEDSUM,PLAN,QTY` resolves QTY in PLAN on each read. A missing name or
broken range returns NAME. The [subtotal reader](subtotal.vva) accepts
a sparse range or one dense numeric column imported with
`PREVIEW,2,,3` (1–512 fields in A1 order). Both return SUM, numeric
count and checked i64 total. A blank total means there were no numbers.
A text or error cell and the first overflowing addition give the address.
PREVIEW leaves the book unchanged.

`SOURCES,A1:C3,PLAN!A1:B2,A` traces the quantity fields and declaration
for SKU A. ROOT lists each key and quantity address. SOURCE gives the
address, type, displayed value, original spelling and direct dependencies
for every reachable cell, including blanks. Rows follow breadth-first
order, quantities before the declaration and equal-depth ties in discovery
order. Repeated references share one row. SOURCES ends with revision,
cell count and edge count. Over 4,096 edges returns TRACE_SIZE without
a partial graph. Lookup dependencies include all potential candidates.

## Exception rules

`RULE,A,3,MISMATCH,MISSING` replaces SKU A's [rule](exceptions.vva).
Up to 128 rules live in the command stream across workbook changes.
RULES writes replayable commands, separate from checkpoints. List one or
more distinct classes among MISMATCH, MISSING and EXTRA. For a numeric
mismatch the absolute difference must fit i64 and be at most the
nonnegative tolerance. Blanks against numbers always block. Other listed
classes are allowed irrespective of the amount.

`EXCEPTIONS,A1:C3,PLAN!A1:B2` emits ALLOW or BLOCK for each difference
and ends with the blocked count and number of rule calls. Unlisted SKUs
block. Each rule caches its last successful class and pair of totals.
Replacing a rule drops just its own cached answer. An overflow returns
only ERR,OVERFLOW. Earlier successful calls may still warm the cache.

`PAIRED,A1:C5` computes SUBTOTAL in two host-free arms. Assign new
keys alternately and send all rows of each key to the same arm, retaining
delivery order. Merge by key. For both paths validate key, amount and
note before each addition. Report the first bad row, including an earlier
overflow in either arm. Threads widths 1 and 2 authorize the tested
schedules. No overlap measurement or worker messages are required.

## Ledger files

`LEDGER,deliveries.csv` opens a regular file by basename under root.
The [reader](ledger.vva) accepts up to 65,536 UTF-8 bytes and 160
headerless rows of SKU, nullable signed i64 quantity and optional note.
Use LF or CRLF, optional final terminator, doubled quotes and whole-field
quoting for embedded commas, quotes and newlines. Empty notes and amounts
are blank. SKUs are always text. In the one-line workbook projection
double each backslash and encode CR and LF as literal `\r` and `\n`.
The 1,024-byte field bound includes the leading text marker and escapes.
The 320-cell workbook limit and the 128-row audit and grouping limits
still apply. On success each OFFSET gives the one-based row and half-open
byte range including its terminator, followed by OK,0. A malformed record
returns its byte position or record start without publishing any rows,
offsets or history changes.

## Reviewed corrections

`REVIEW,A1:C3,PLAN!A1:B2,E1:F2` freezes the comparison at the current
revision and lists differences. The last range is a two-column receipt
area the same size as the declarations, on another sheet. Neither
destination may overlap the deliveries. A new successful review replaces
the previous one. A reset or resume clears it. Even an edit followed by
undo makes it stale.

`ACCEPT,v,A,B` replaces the two declared sums with the frozen actual
amounts, saving each SKU and previous declaration in the corresponding
receipt row. Choose 1–42 distinct MISMATCH keys. Missing or extra rows
need explicit edits. Occupied receipts or writes to formula inputs refuse
publication. One validated BATCH supplies history, checkpoint replay and
undo for all accepted rows. Reviews themselves stay in memory.

## Competing writers

Keep a stable session.lock in the private root. Every writer takes a
nonblocking exclusive file lock across comparison, staging, rename
and sync. BUSY leaves the file untouched. CHECKPOINT requires exact
session bytes from the last RESUME or successful save. A fresh import
can only create a new session. STALE leaves the live workbook intact.

For a stale save, `RETRY,v` checks both journals against the exact saved
base under the same lock. Only nonempty SET suffixes qualify. A changed
base, structural operations or a BATCH require manual reconciliation
(DIVERGED). The conflict key is the destination cell after address
resolution. For each overlap CONFLICT gives the address, then local and
saved type, displayed value and raw spelling. No edits are saved on
conflict. Disjoint destinations reapply as one batch on the latest
book, so formulas can see new inputs. Reopen after a SYNC error before
attempting further publication.

## Recovery boundary

`RECOVER` reads the published session, validates its embedded revision,
replays the journal and checks the resulting graph before replacing the
current book. Even a complete session.next is uncommitted. A subsequent
locked save removes that orphan. A missing or invalid published file
leaves the live book alone.

The checker interrupts real processes after private creation, write,
file sync, rename and directory sync. Fresh processes verify both edge
directions, names, totals and history. A separate model assumes a durable
prior session and a local filesystem with atomic old-or-new rename after
a crash, file sync preserving content and directory sync preserving the
rename. Before rename the old session wins. After rename but before a
successful directory sync either version may survive. Afterwards the new
one must survive. These are modeled losses of unsynced writes and names.
No physical power failure is tested.

## Closed periods

Run [periods.txt](fixtures/periods.txt) in a fresh state directory with the
usual input, out, root and threads grants. Each
`CLOSE,jan,A1:C4,PLAN!A1:B3` publishes Inventory, Declared and Differences
together for the pinned Row Query peer. Differences carries the
text SKU, nullable i64 actual and declared totals, and text reason.
All three files use the audit encoding and per-table bounds. A closed
name cannot be reused. The checker compares both left joins and the
discrepancy scan with SQLite for all three snapshots after a late delivery.

## Reversals

Use `REVERSALS,A1:E5` on up to 128 deliveries. Append a unique nonempty
text ID and an optional prior ID to each SKU, quantity and note. Positive
deliveries leave the last field blank. A reversal must be negative and
reference an earlier positive delivery of the same SKU. Partial reversals
can continue until the remaining balance reaches zero. An invalid row
or intermediate subtotal overflow rejects the entire query. The result
gives SUBTOTAL rows followed by BALANCE for each original ID, its
quantity address and remaining amount in input order.

## Monthly changes

Run [months.txt](fixtures/months.txt) with the usual grants. Capture
reconciled months in increasing YYYYMM order with
`MONTH,202601,A1:C2,PLAN!A1:B2`. Keep the last 12 successful captures in
this input stream across edits and reloads. Each label identifies one
snapshot, even when workbook revisions repeat. Checkpoints omit the feed.

`FEED,202601` emits each subsequent STEP with old and new month and
revision, including steps without changes. For each changed SKU in key
order ITEM contains its prior and next category, actual and declared
totals. ABSENT means neither range contained that key. MISSING and EXTRA
distinguish a blank sum from an absent row. FEED ends with the current
cursor and the number of ITEM rows. Unknown or expired cursors return
ERR,CURSOR. A refused capture never evicts a month.

## Comparing a file directly

`COMPAREFILE,deliveries.csv,PLAN!A1:B2` compares a complete ledger
under the root grant with up to 128 live declarations. The file has
its own 320-cell budget and may use all 160 rows. An empty file has
no actual groups. The result uses RECONCILE records. Delivery errors
name file positions starting at A1. Declaration errors name workbook
addresses. The operation preserves workbook cells, revision, history
and checkpoint state. The original SUBTOTAL and RECONCILE limits hold.

To compare a quoted file without importing over the declarations, run
these commands after the setup above.

```sh
printf '"bolt",2,"bin, 1"\nnut,5,\nbolt,3,\n' > "$state/deliveries.csv"
printf 'IMPORT,2\nbolt,5\nnut,4\nCOMPAREFILE,deliveries.csv,A1:B2\n' |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant root="$state" --grant threads=1
```

The nut count differs by one. The two bolt deliveries match the five
declared units.

## Focused checks

Replace `--through 42` with `--stage 29` to exercise selection alone.
Use exactly one option. Each focused run adds first:03 (arithmetic),
first:11 (53 columns) and first:04 (unfinished sum), numbered from one.
The full run includes every earlier case and control once. Counts include
one ID per multi-step control. Record counts include only comparisons
that return a line count. Checkpoint 29 verifies the sample against the
original generator and proves that omission of first:04 fails accounting.

## Restart a monthly comparison

Use `ARCHIVE` in place of CLOSE to include a private **whole workbook**
snapshot named source, including cells outside the selected ranges.
Keep this directory private and stable. CLOSE still writes only the four
public files. After restarting, enter
`RESTORE,202601,jan,1,202602,feb,2,202603,mar,3` and `FEED,202601`.
Each triple specifies an increasing month, archive and expected revision.
Recalc rebuilds all three workbooks, regenerates and compares every public
file, then replaces the feed together. Missing or inconsistent files fail
without changing the feed. Workbook checksums catch accidental damage.
They provide no authentication. The reader allows 4 MiB plus 128 bytes per file.

## Carry a balance

Run [the carry demo](fixtures/carry.txt) with the grants above in a fresh
private directory. `CARRY,jan,1` requires the same live revision and
canonical workbook as the validated archive. A late edit makes the old
carry stale. Close again under a new name. Success starts a new workbook
at revision zero with sorted STOCK keys in A and exact inventory totals
in B, including blanks. Declaration-only keys contribute no inventory.
The previous archive remains byte-for-byte unchanged. Duplicate archive
names still fail. A forced-text key must fit the 1024-byte cell limit.

`VARIANCE,B1:B2,7` returns the absolute distance of a numeric sum
from 7. Blanks contribute zero. At most 512 cells are accepted.
An unrepresentable magnitude or intermediate sum fails with OVERFLOW.

## Grouped movements

`MOVEMENTS,A1:C2,A3:C5` partitions up to 128 inventory rows by
first key appearance, keeping every signed quantity in page order.
`MOVEMENTS` alone returns zero groups. Run `--stage 33` on either engine
to export Row Query at `394a50339cc6136dc472e6f3316dfa807c227b21` with
LICENSE and NOTICE, copy [Groups](groups.vva) unchanged and run the
[second entry](peer/movements.vva) with input and out. The adapter
expects the test subset of simple keys and non-null quantities.

`TOLERANCE,jan,3` installs or replaces one of twelve stream-local rules.
`ASSESS,jan,A1:C3,PLAN!A1:B2` counts blocked differences. Numeric
differences up to and including the period tolerance pass. Missing,
unrepresentable or unmatched blank values block.

`CONTRIBUTIONS,A1:C3,PLAN!A1:B1,A` reads delivery quantities,
then resumes the same borrowed iterator for the declaration.
Each page shows the cell address and its current numeric value or blank.
The borrow ends before the next edit.

`BALANCES,deliveries.csv,PLAN!B4:B5` compares an entire imported
quantity column with a live numeric range. It reports the revision
and both sums. A ledger error includes the one-based STOCK record
(zero before parsing), a formula error the failing address.
Neither operation edits the workbook.

## Running subtotals

`RUNNING,C1,A1:A2,B1:B2` freezes numeric inputs for two independent
running totals with common opening cell C1. Blanks contribute zero.
Each rectangle admits 512 entries. Validate both inputs before summing.
On overflow report the first dependency in argument then row-major order.
Width one serializes the arms. Width two allows a native worker.
Checkpoint 37 samples the child task directory on Linux while it processes
bounded batches after a readiness reply. It requires a second task.

A [sealed balance](carry.vva) binds the archive name and dependency
revision to the checked comparison. The exporter can consume it only
through its methods. Changing a formula input requires a new archive,
even when the selected range itself was untouched.

The reconciliation [count contract](counts.vva) requires at most
one match per row and checks the remaining count against the entry
values. Checkpoint 39 also exercises zero rows, a static 4-of-3
refusal and the return trap for counting a single match twice.

`ALLOCATE,v,-5,A1:C1` writes -2, -2, -1 as one undoable edit.
It replaces up to 128 cells in row-major order. Division truncates
toward zero and the first cells receive one signed remainder unit each.

## Restart at selection

Use a private single-writer directory with stable archives. After ARCHIVE,
`PREPARE,jan,1` writes and syncs a complete opening and its source identity
in .pending. `SELECT,jan,1` checks that candidate against the current
workbook and archive, renames it to .opening and syncs the directory.
Neither command changes the live book. `OPENING` revalidates every byte
against that archive, reports its identity and replaces the live book
at revision zero. It ignores pending data. Repeated recovery loads the
same corrected balances without applying a delta twice.

Checkpoint 41 kills the waiting process after each acknowledged command.
After PREPARE the prior selection survives. After SELECT the new one
survives. It also injects a mixed image. Assume atomic same-directory
rename and working file and directory sync. A sync error after rename
leaves uncertain durability. The separate session model at checkpoint 24
drops unsynced bytes and names. Neither test simulates physical power loss.

Inspect a selection with `ORIGIN,jan,1` without replacing a working
book or its undo history. A callback receives each opening balance,
including blanks. Each CSV row names the archive, source revision,
destination quantity cell, key and signed total. A different name or
revision returns ERR,STALE. Missing selection returns ERR,EMPTY.

To reproduce a stale carry and the fresh close, use the setup above
and a new private directory. Expect one ERR,STALE after the correction,
then A with 2 units and B with a blank quantity.

```sh
carry=$(mktemp -d target/recalc-carry.XXXXXXXX)
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out --grant root="$carry" --grant threads=1 < "$p/fixtures/carry.txt"
```
