# Duty Roster

At the repository root with a valvalia executable and its adjacent library, Python 3 and rustc in PATH for comparisons:

```sh
mkdir -p target
export VALVALIA_COMPILER=/path/to/valvalia
p=examples/programs/dutyroster
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/01.in"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
```

One command per line. Input fits 262144 bytes, lines fit 256 bytes of printable ASCII with spaces or tabs. A syntax error shows the one-based row and byte column of the field. Times are signed UTC minutes from midnight on day zero, with exclusive ends. Use `shift DAY HH:MM OFFSET DURATION` to translate a local start. Days run from 0 to 36524, offsets from -720 to +720 minutes east of UTC and durations from 1 to 10080 elapsed minutes.

Define `zone NAME OFFSET` then `change NAME UTC NEW_OFFSET` in increasing UTC order with over 2880 minutes between changes. Supply up to 32 zones and 128 changes per zone. Use 1–24 ASCII letters, digits, underscores or hyphens for names. `at NAME DAY HH:MM DURATION earlier|later` chooses the first or last matching UTC minute, or prints `skip` in a gap. Use `reset` to start a new roster.

Declare zones before the first series. Use `series ID TEAM PERSON ZONE DAY HH:MM DURATION earlier|later daily|weekly COUNT` for 1–64 local starts, all within the day limit. IDs are unique from 1 to 99999. Up to 64 series on 16 teams. `list` prints each ID and zero-based ordinal in declaration order, including skips.

`show LO HI` uses -720 ≤ LO < HI ≤ 52606800. Each span gives the active IDs and names in numeric key order, or a dash for no cover. Totals count uncovered minutes, singly covered minutes and minutes with two or more duties.

`cancel ID ORD`, `restore ID ORD` and `move ID ORD DAY HH:MM earlier|later` replace one exception. A move keeps the original zone and duration. It can revive a skipped start but cannot target a missing minute.

`verify` cross-checks the per-team start indexes against fresh expansion immediately, after each edit and for each query until reset. The ordered map uses a signed UTC minute times 6,400,000 plus the key. The lower bound is LO minus the longest elapsed duration ever inserted for the team plus one. This can look back at most 10079 minutes. Exact end times eliminate false positives.

Between `batch LO HI` and `end`, give 1–128 edits on distinct keys. The first invalid edit (one-based) wins, then the first uncovered interval. Overlap is allowed. A rejected batch leaves all duties unchanged.

`trace` prints numeric proposals until reset. Teams are numbered from zero on first appearance. A proposal shows the request, team, removals (-), additions (+), untouched overlapping duties (=) and error positions (!). Delivery runs from the last team to the first. Only the owner borrows display names.

`hold` instead of `end` pauses publication after collecting proposals. `replay OLD_ID` sends an earlier commit while paused. All workers reject that decision and keep the current patches. `decide` completes the current transaction. Each worker must acknowledge exactly the requested decision before another operation. `inventory` reads original keys, current exceptions and the ordered start index back from every team. `read LO HI` sweeps a fresh copy of the worker indexes. With `verify`, a discard compares both projections before and after. The checker also installs a discard mutant in a temporary directory and requires the precise incorrect outcome for `fixtures/discard.in`.

`abort` after `hold` forces discard even when the proposal covers the interval. `close` and EOF discard unfinished work and check that every worker is idle. With tracing they print the final inventory. Use `reset` after an explicit close to start again.

In [the weekly handover](fixtures/10.in) one zone moves back an hour. The second local 01:00 starts at UTC 10200, leaving the interval 10140–10200 uncovered. A single move to local 00:00 on day 7 restores the handover.

## Cost comparison

`measure fresh` and `measure index` reset counters and select a query method for both `show` and proposals. `counts` prints starts expanded, candidate intervals examined, staged patches and logical message bytes since the last selection. Both paths maintain the live index. Counts exclude registration, direct edits, verification scans and allocations. They include the full inventory exchange on discard. There is no wire transport. [The cost model](metrics.vva) counts 8 bytes per integer and 1 per tag or flag, reserves all optional payload fields, and counts each task only for the receiving team. The request itself is shared during a pass.

The [workload](speed.py) uses four teams, eight series per team, 14 starts each, 24 one-day queries, eight single moves, four restorations and four rejected batches. The timed interval covers a complete process with input and output. For the interpreter this includes loading and checking freshly emitted IR. Native and Rust use prebuilt binaries. The Rust witness compiles the same parser and owner with [scoped threads](passes.rs) and [complete trial schedules](worker.rs). Python computes the expected output independently.

```sh
rustc --edition=2021 -O -Adead_code "$p/compare.rs" -o target/duty-rust
target/duty-rust < "$p/fixtures/discard.in"
python3 -B "$p/speed.py" interpreter
python3 -B "$p/speed.py" native
```

On one shared Linux host, the serial valvalia passes gave the following single-launch observations. Times include startup and are especially noisy for millisecond runs. The [19-line reduction](fixtures/reduced.vva) isolates the original long range and returns 192 on each engine.

| Query path | Expanded | Examined | Interpreter | Native | Scoped Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh | 12544 | 12544 | 20.021 s | 2.001 ms | 2.889 ms |
| Index with seven-day bound | 0 | 5013 | 9.923 s | 2.262 ms | 2.363 ms |
| Index with team bound | 0 | 896 | 7.930 s | 1.135 ms | 2.435 ms |

Every run staged eight patches and counted 198784 payload bytes. The tighter bound preserves maximum-duration cases and raises the lookback when a formerly skipped duty enters the index.

[Six negative tests](mistakes.py) run a passing twin first, then require the first diagnostic at the intended site. They cover returning a view into a local table, growing a borrowed name table, erasing through a live range, reading a moved proposal, giving two arms the same mutable index and printing inside an arm. Rust checks the five shared rules with scoped threads for the two arms. The stdout restriction belongs to valvalia.
