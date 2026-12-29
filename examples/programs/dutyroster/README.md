# Duty Roster

At the repository root with a valvalia executable and its adjacent library, Python 3 and rustc in PATH for comparisons:

```sh
mkdir -p target
export VALVALIA_COMPILER=/path/to/valvalia
p=examples/programs/dutyroster
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/01.in"
python3 -B "$p/check.py" interpreter --through 9
python3 -B "$p/check.py" native --through 9
```

One command per line. Input fits 262144 bytes, lines fit 256 bytes of printable ASCII with spaces or tabs. A syntax error shows the one-based row and byte column of the field. Times are signed UTC minutes from midnight on day zero, with exclusive ends. Use `shift DAY HH:MM OFFSET DURATION` to translate a local start. Days run from 0 to 36524, offsets from -720 to +720 minutes east of UTC and durations from 1 to 10080 elapsed minutes.

Define `zone NAME OFFSET` then `change NAME UTC NEW_OFFSET` in increasing UTC order with over 2880 minutes between changes. Supply up to 32 zones and 128 changes per zone. Use 1–24 ASCII letters, digits, underscores or hyphens for names. `at NAME DAY HH:MM DURATION earlier|later` chooses the first or last matching UTC minute, or prints `skip` in a gap. Use `reset` to start a new roster.

Declare zones before the first series. Use `series ID TEAM PERSON ZONE DAY HH:MM DURATION earlier|later daily|weekly COUNT` for 1–64 local starts, all within the day limit. IDs are unique from 1 to 99999. Up to 64 series on 16 teams. `list` prints each ID and zero-based ordinal in declaration order, including skips.

`show LO HI` uses -720 ≤ LO < HI ≤ 52606800. Each span gives the active IDs and names in numeric key order, or a dash for no cover. Totals count uncovered minutes, singly covered minutes and minutes with two or more duties.

`cancel ID ORD`, `restore ID ORD` and `move ID ORD DAY HH:MM earlier|later` replace one exception. A move keeps the original zone and duration. It can revive a skipped start but cannot target a missing minute.

`verify` cross-checks the per-team start indexes against fresh expansion immediately, after each edit and for each query until reset. The ordered map uses a signed UTC minute times 6,400,000 plus the key. Its range starts 10079 minutes before LO, then exact end times eliminate false positives.

Between `batch LO HI` and `end`, give 1–128 edits on distinct keys. The first invalid edit (one-based) wins, then the first uncovered interval. Overlap is allowed. A rejected batch leaves all duties unchanged.

`trace` prints numeric proposals until reset. Teams are numbered from zero on first appearance. A proposal shows the request, team, removals (-), additions (+), untouched overlapping duties (=) and error positions (!). Delivery runs from the last team to the first. Only the owner borrows display names.

`hold` instead of `end` pauses publication after collecting proposals. `replay OLD_ID` sends an earlier commit while paused. All workers reject that decision and keep the current patches. `decide` completes the current transaction. Each worker must acknowledge exactly the requested decision before another operation. `inventory` reads original keys, current exceptions and the ordered start index back from every team. `read LO HI` sweeps a fresh copy of the worker indexes. With `verify`, a discard compares both projections before and after. The checker also installs a discard mutant in a temporary directory and requires the precise incorrect outcome for `fixtures/discard.in`.
