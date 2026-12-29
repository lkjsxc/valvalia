# Duty Roster

Use supplied clock changes to find gaps and overlaps in an on-call roster. The owner publishes a batch only if its entire UTC window stays covered. The schedule lives for one input stream. All examples use invented data.

## Run

Run from the repository root. Set the path to a valvalia executable with its library beside it. The checks use Python 3, rustc and Linux with procfs. Run one engine at a time.

```sh
mkdir -p target
export VALVALIA_COMPILER=/path/to/valvalia
p=examples/programs/dutyroster
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out --grant threads=4 < "$p/fixtures/10.in"
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
```

For the [weekly handover](fixtures/10.in), the second team starts at 01:00 local time in a zone that moves back an hour. On day seven that means UTC 10200. A move to local 00:00 closes the gap from 10140 to 10200.

## Commands and limits

Use one command per line. Input fits 262144 bytes, lines fit 256 bytes of printable ASCII with spaces or tabs. Invalid UTF-8 rejects the whole input. A command outside a batch with a syntax error shows the one-based row and byte column of the field. Times are signed UTC minutes from midnight on day zero, with exclusive ends. Use `shift DAY HH:MM OFFSET DURATION` to translate a local start. Days run from 0 to 36524, offsets from -720 to +720 minutes east of UTC and durations from 1 to 10080 elapsed minutes.

Define `zone NAME OFFSET` then `change NAME UTC NEW_OFFSET` in increasing UTC order with over 2880 minutes between changes. Supply up to 32 zones and 128 changes per zone. Use 1–24 ASCII letters, digits, underscores or hyphens for names. `at NAME DAY HH:MM DURATION earlier|later` chooses the first or last matching UTC minute, or prints `skip` in a gap. Use `reset` to start a new roster.

Declare zones before the first series. Use `series ID TEAM PERSON ZONE DAY HH:MM DURATION earlier|later daily|weekly COUNT` for 1–64 local starts, all within the day limit. IDs are unique from 1 to 99999. Up to 64 series on 16 teams. `list` prints each ID and zero-based ordinal in declaration order, including skips.

`show LO HI` uses -720 ≤ LO < HI ≤ 52606800. Each span gives the active IDs and names in numeric key order, or a dash for no cover. Totals count uncovered minutes, singly covered minutes and minutes with two or more duties.

`cancel ID ORD`, `restore ID ORD` and `move ID ORD DAY HH:MM earlier|later` replace one exception. A move keeps the original zone and duration. It can revive a skipped start but cannot target a missing minute.

`verify` cross-checks the per-team start indexes against fresh expansion immediately, after each edit and for each query until reset. The ordered map uses a signed UTC minute times 6,400,000 plus the key. The lower bound is LO minus the longest elapsed duration ever inserted for the team plus one. This can look back at most 10079 minutes. Exact end times eliminate false positives.

Between `batch LO HI` and `end`, give 1–128 edits on distinct keys. The first invalid edit (one-based) wins, then the first uncovered interval. Overlap is allowed. A rejected batch leaves all duties unchanged. A malformed batch header rejects the following edits through the terminator. A malformed edit counts as a batch error.

`trace` prints numeric proposals until reset. Teams are numbered from zero on first appearance. A proposal shows the request, team, removals (-), additions (+), untouched overlapping duties (=) and error positions (!). Delivery runs from the last team to the first. Only the owner borrows display names.

`hold` instead of `end` pauses publication after collecting proposals. `replay OLD_ID` sends an earlier commit while paused. All workers reject that decision and keep the current patches. `decide` completes the current transaction. Each worker must acknowledge exactly the requested decision before another operation. `inventory` reads original keys, current exceptions and the ordered start index back from every team. `read LO HI` sweeps a fresh copy of the worker indexes. With `verify`, [the owner](audit.vva) checks original ordinals, the two live projections and every component of each proposal. It recomputes the first gap by counting events at each minute with a change. A discard compares all rows before and after, including those outside the window. The checker also installs a discard mutant in a temporary directory and requires the precise incorrect outcome for `fixtures/discard.in`.

During a hold, `preview` shows the current and proposed coverage of the protected interval and the expected decision. It reads fresh worker inventories without publishing. Invalid edits have no trial schedule to show. [The preview fixture](fixtures/13.in) checks an exchange and a cancellation before and after replay.

`abort` after `hold` forces discard even when the proposal covers the interval. `close` and EOF discard unfinished work and check that every worker is idle. With tracing they print the final inventory. Use `reset` after an explicit close to start again.

## Joined passes

Use `order forward` (default) or `order reverse` to run the [three passes](passes.vva) over persistent team records with `std::slice::par_for_each`. Reversal changes physical slot order and keeps team numbers stable. `order serial` visits the same records in a loop. Only the owner reads stdin and writes stdout.

1. Each worker reads its live index, stages patches separately and puts a numeric proposal into its own slot. After the join the owner takes each proposal, checks the request and team, and gathers them in descending team order. It selects errors by edit position, then checks the union of all teams' coverage.
2. Every team receives the decision, including teams with no edits. A matching commit installs the patches. Discard drops them. The worker remembers the request number to prevent double application. After the join the owner checks acknowledgements in ascending team order.
3. A read pass puts an owned snapshot in each slot. Every read has a new ID, even within the same transaction. The owner validates it and collects in ascending team order. The printed `live` number identifies the most recent batch. The owner reads after every discard and can also request a snapshot before publication.

Use `lose` in place of `end` to drop all replies after the proposal join. In the [four-team test](threads.py) four workers still hold pending patches. An explicit discard then retires all four. A future `phase` could handle per-slot messages and ordered collection. A `Pool` could also own the records and validate reply versions. Neither is used here. Team membership, input priority, coverage, pending changes, replay checks, acknowledgement and shutdown remain program responsibilities.

## Checks

Use `--through N` for cumulative stages 1 to 13. Fixtures 01 to 11 form one stream, so reported line numbers include the preceding inputs. [The Python reference](oracle.py) enumerates UTC minutes to invert each zone and joins neighbouring minutes with equal active keys. It checks 492 clock combinations and 32 two-team move trials with a fresh roster each time. [The thread checks](threads.py) rebuild each roster from original ordinals and committed exceptions. They compare serial, forward and reverse orders at grants 1, 2 and 4 on the selected engine, including four successive discards followed by two commits.

The checker requires paired calls in three distinct emitted `visit_chunks` bodies. A thread grant bounds the execution width including the caller. Serial fallback is possible. On Linux the native sample polls both `/proc/PID/task` and `Threads` in `/proc/PID/status` during 500 batches and reads. Counts are snapshots. They can miss short runs and include exiting threads. They do not measure simultaneous worker calls. See [the native call contract](../../../docs/ir.md#native-paired-calls).

One run on Linux x86-64 gave the following peaks. The excess in the last two rows warrants a look at task lifetime if a strict OS task ceiling is required.

| Grant | Samples | Peak task directory entries | Peak reported Threads |
| ---: | ---: | ---: | ---: |
| 1 | 17 | 1 | 1 |
| 2 | 163 | 3 | 2 |
| 4 | 301 | 5 | 5 |

## Cost comparison

`measure fresh` and `measure index` reset counters and select a query method for both `show` and proposals. `counts` prints starts expanded, candidate intervals examined, staged patches and logical message bytes since the last selection. Both paths maintain the live index. Counts exclude registration, direct edits, verification scans and allocations. They include the full inventory exchange on discard. There is no wire transport. [The cost model](metrics.vva) counts 8 bytes per integer and 1 per tag or flag, reserves all optional payload fields, and counts each task only for the receiving team. The request itself is shared during a pass.

The [workload](speed.py) uses four teams, eight series per team, 14 starts each, 24 one-day queries, eight single moves, four restorations and four rejected batches. The timed interval covers a complete process with input and output. For the interpreter this includes loading and checking freshly emitted IR. Native and Rust use prebuilt binaries. The Rust witness compiles the same parser and owner with [scoped threads](passes.rs) and [complete trial schedules](worker.rs). Python computes the expected output independently.

```sh
rustc --edition=2021 -O -Adead_code "$p/compare.rs" -o target/duty-rust
target/duty-rust < "$p/fixtures/discard.in"
python3 -B "$p/speed.py" interpreter
python3 -B "$p/speed.py" native
"$VALVALIA_COMPILER" run "$p/fixtures/reduced.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter
"$VALVALIA_COMPILER" run "$p/fixtures/reduced.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native
```

The table records stage 11 on a shared Linux x86-64 host with an AMD Ryzen 9 9955HX, before the parallel passes. The current benchmark uses a thread grant of one for valvalia. Times include startup and are especially noisy for millisecond runs. The [19-line reduction](fixtures/reduced.vva) isolates the original long range and returns 192 on each engine.

| Query path | Expanded | Examined | Interpreter | Native | Scoped Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh | 12544 | 12544 | 20.021 s | 2.001 ms | 2.889 ms |
| Index with seven-day bound | 0 | 5013 | 9.923 s | 2.262 ms | 2.363 ms |
| Index with team bound | 0 | 896 | 7.930 s | 1.135 ms | 2.435 ms |

In the stage 11 sample, interpreter time divided by native time was about 10006 for fresh expansion and 6987 for the tighter index. Every run staged eight patches and counted 198784 payload bytes. The tighter bound preserves maximum-duration cases and raises the lookback when a formerly skipped duty enters the index.

[Six negative tests](mistakes.py) run a passing twin first, then require the first diagnostic at the intended site. They cover returning a view into a local table, growing a borrowed name table, erasing through a live range, reading a moved proposal, giving two arms the same mutable index and printing inside an arm. Rust checks the five shared rules with scoped threads for the two arms. The stdout restriction belongs to valvalia.
