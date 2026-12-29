# Tab Complete

Complete a word at a byte cursor using invented catalogs on standard input.
The program only reads lines and writes reports. It has no shell, history,
filesystem or display access.

## Run

From the repository root, set `VALVALIA_COMPILER` to the absolute path of a
valvalia binary with its library beside it. The checks here use the compiler
and library from `68b1964e6`, Python 3, Rust 1.97 and Linux with `/proc`.

~~~sh
set -eu
V="$VALVALIA_COMPILER"
P=examples/programs/tabcomplete
mkdir -p target/tabcomplete
"$V" run "$P/main.vva" --no-store --library-dir "$(dirname "$V")/library" \
  --engine native --grant input --grant out --grant threads=2 \
  < "$P/live.in" > target/tabcomplete/live.out
diff -u "$P/live.out" target/tabcomplete/live.out
~~~

The same command works with `--engine interpreter`. Independent records and
serial replay need just `input` and `out`. Only the owner reads or writes.
The scoped path works at width one. A thread grant is a maximum for paired
work, independent of the number of providers.

Here is a complete exchange with the cursor between the two letters inside
`"ab"`. Provider 8 offers `a b`. After accepting the first choice, the
original request is inactive.

~~~text
L1:8:3:bin1:0:0:3:a b2:4:"ab"
+p1:
+a1:0:2:4:"ab"
+z
~~~

~~~text
request 1
.
page 1 8 1 1 0 1 1 1
slot 8 1 1 1 1
partial 1
hit 3:a b 8 0 1:  0 4
final 1 1
edit 5 5:"a b"
.
applied 1 5 5:"a b"
slot 8 1 1 1 1
partial 1
hit 3:a b 8 0 1:  0 4
.
closed 1
.
~~~

[The longer exchange](live.in) holds pages, advances only one receipt, types
ahead, replaces a provider and reopens. [Its answers](live.out) include the
errors and terminators.

## Records

Send one printable ASCII frame per LF. A nonempty final frame can omit the
LF. The maximum frame length is 65,536 bytes before LF. A reply is at most
262,144 bytes plus a terminating `.` line, even for an empty report. Errors
replace the whole reply body with `error KIND AT`. Framing errors use a
zero-based frame position. Cursor, split, quote and escape errors refer to
the line. Size and state errors can give the offending value or bound.

A number is unsigned decimal digits followed by `:`. A field is a number
followed by exactly that many bytes. For example `3:a b` includes the space.
There is no separator between inputs. In this grammar uppercase names denote
numbers, lowercase names denote fields or defined groups, and `*` repeats
the group the indicated number of times.

~~~text
sources  = COUNT provider*COUNT
provider = ID label ROWS row*ROWS
row      = command ARG name
input    = CURSOR line
budgets  = COUNT BUDGET*COUNT
~~~

- Use 0 to 8 providers. IDs are distinct and at most 1,000,000. Each provider
  has 0 to 128 rows in file order. Labels and names are nonempty. Labels,
  commands and names have at most 128 bytes.
- A command candidate has an empty command field and `ARG` zero. Argument
  candidates name the exact decoded command and a word number from 1 to 512.
  An unknown command has no argument rows.
- An input or edited line has at most 512 bytes. Cursors count from zero
  through the line length inclusive. All word and row indices start at zero.

The first byte selects a record. In the table, write the literal tag followed
by the payload with no spaces between groups.

| Tag | Payload | Reply |
| --- | --- | --- |
| `I` | `sources input` | Line, providers and rows, as in [sample.in](sample.in) and its [reply body](sample.out) |
| `W` | `sources input` | One `word start end field(decoded) byte_end...` per word |
| `C` | `sources input` | `cursor word_number start end field(left) field(right)` |
| `P` | `sources input` | `prefix id row field(name) field(left)` for each eligible prefix in file order |
| `M` | `sources N input*N` | Up to 256 queries, each with `matches count` and ordered hits |
| `E` | `sources N input*N` | Same, with `edit cursor field(line)` after each hit |
| `S` | `sources input N action*N` | Serial replay, at most 128 actions |
| `T` | `sources input N action*N` | Scoped replay of the same actions |
| `L` | `sources input` | Open one live scoped session and return `request number` |
| `+` | One action or `?` | Advance or inspect the live session |

Spaces split words outside double quotes. Adjacent pieces form one word,
including empty quotes. A backslash anywhere quotes the next byte. Unclosed
quotes and trailing backslashes are errors. A raw span `[start,end)` owns
cursor positions `start` through `end` inclusive. A gap gives an empty span at
the cursor. Each decoded byte whose raw end is at or before the cursor goes
on the left. Splitting a backslash from the escaped byte is an error.

Each hit is `hit field(name) id row field(middle) start end`. A name must
equal the concatenation of left, middle and right, with no overlap. Compare
decoded bytes, choose the lowest numeric ID then earliest row for duplicates,
and sort by name. `M` and `E` check the prefix index against a scan. The edit
replaces the whole raw span with a double-quoted name, escaping quote and
backslash. The cursor follows the closing quote. The engine reparses the
result, checking neighboring words and all bytes outside the replacement.

## Requests and pages

Scripts start at request 1 and end by dropping all state. Live request numbers
increase across closes up to 1,000,000. Each live open allows 128 action
attempts, excluding inspection and close. Other records leave that session
alone. There is at most one active request, one saved batch, one outstanding
page per provider and two stored final results.

| Action | Effect |
| --- | --- |
| `n input` | Start fresh, even for a cursor move or an identical line |
| `x provider` | Replace the named ID, increment its version and restart all providers |
| `p BUDGET`, `h BUDGET` | Run one pass per unfinished provider, delivering immediately or holding the new batch |
| `f budgets`, `g budgets` | Like `p` and `h` with a budget per provider in original order, each from 0 to 128 |
| `o ID`, `d` | Deliver one or all saved pages again, preserving the originals |
| `w`, `r` | Toggle worker positions or toggle delivery order after the join |
| `!` plus one letter | Deliver a modified copy of the first saved page for refusal tests |
| `a NUMBER RANK input` | Select a zero-based final rank by its request number and observed original input |
| `u` | Begin another request on the applied result |
| `c`, `z` | Cancel the request or close the session. Close must end a script |

The `!` letters change provider (`i`), version (`v`), request (`r`), pass
(`p`), start (`s`), end (`e`), done (`d`) or hit source (`h`). A refusal
leaves the correct page available. An unfinished provider sends a page even
for zero budget or zero hits. A provider with no rows signals done on its
first pass. Coverage uses row order even when lookup uses sorted keys.

- `page request id version pass start end done count` acknowledges a page.
  `slot id produced accepted pass done` distinguishes the worker's next row
  from the owner's accepted position. The last two fields describe receipt.
  Done is 0 or 1. `reject reason` can include the page's request and ID.
- `partial count` lists winners so far, including the last snapshot after
  cancellation. A later lower ID can win. `final request count` lists edits
  in hit order once every provider is done. Applying needs the same request,
  line, cursor and catalog versions. It ends that request.
- `+?` lists the request, provider versions, accepted pass and range, expected
  end, row count, pending state, discarded hits, saved pages and each stored
  selection's applicability. An applied edit is echoed. Closing releases
  all saved data. A failed internal check or oversized publication retires
  the live session.

## Lifetimes and scheduling

[words.vva](words.vva) lends a plain slice or a spelling decoded into an
already initialized scratch string. The pinned compiler rejects borrowing
conditionally initialized storage. [route.vva](route.vva) uses a generic
filter with a concrete borrowed query as the trait method argument. It
captures the prefix field in the iterator. The regional trait parameter
behind a reference and returning the field through a captured query
reference were refused on this compiler. All those loans end within a search.

The owner keeps the line, coordinates and decoded query. Frame storage is
released before worker dispatch. Each job owns its decoded query, budget and
slot, including the catalog, index and cursor. Two slots move into
`std::task::spawn` and return with their owned pages after exactly one
`join`. Other counts use `std::slice::par_for_each` over separate records.
The owner checks slot identities and ranges on return, then checks request,
provider, version, pass, interval and done again on receipt. Delivery can be
delayed across input events. A joined reply can already be obsolete when
delivered because the user typed again. No job survives a scoped call.

A future phase could collect producer messages in input order. A pool could
keep slots across rounds, but refusing a reply would leave the worker's
advance intact. A new request still needs to restart its cursor. In a stream,
a zero-budget page would be `Some(empty_page)`. `None` would end that producer.
These are design comparisons. This compiler exposes none of those three calls.

## Verification

Run the engines separately. Cumulative stages 1 through 13 share scratch
files under `target/tabcomplete`. The full interpreter check can take over a
minute. The native check samples Linux task counts in a separate repeated run.

~~~sh
python3 -B "$P/check.py" interpreter --through 13
python3 -B "$P/check.py" native --through 13
rustc --edition=2021 -O "$P/witness.rs" -o target/tabcomplete/comparison
target/tabcomplete/comparison < "$P/sample.in"
python3 -B "$P/overlap.py" native
python3 -B "$P/speed.py" native
target/tabcomplete/comparison --speed < target/tabcomplete/speed.in
~~~

Python writes raw pieces with known byte boundaries, tries every candidate
substring as the middle and recomputes partial winners from accepted rows.
The 129 binary queries cover every cursor in all words of lengths zero through
four against 30 distinct names with duplicates. The Rust comparison has its
own scanner and scoped searches over flat rows for `I W C P M E`. Python
checks the session protocol. The scratch mutation accepts `aba` at position
two in `abba` and agrees at position four. Six ownership mistakes have six
executable twins. Five pairs share Rust rules. The join obligation is
specific to valvalia.

[widths.py](widths.py) locates both paired calls in emitted valvalia IR and
compares all replies with serial replay at grants 1, 2 and 4. It also samples
four slots over 32 repetitions of 96 rounds. Linux `Threads` and the task
directory can briefly show a count above the grant. These observations
include task lifetime and cannot establish how much paired work ran at once.

Only [speed.vva](speed.vva) adds `--grant clock` to `input` and `out`.
Its generated input has no LF. It starts with a workload count, then
`sources N input*N` for each sequence. Each plan times query creation, search,
merge, stale discard and checked edits, excluding compilation, reading and
formatting. Each input sends one page per provider. The first batch arrives
late. The five counters measure names tested after lookup, decoded query and
hit-name bytes copied, pages, stale hits and index builds. Key probes,
index storage, raw line copies and formatting are outside the first two
counters. Compare the scan, rebuild and retained index only after the
complete results agree. Single runs on these tiny catalogs measure the
specific trace and host.
