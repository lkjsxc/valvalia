# Pitwindow

The opening race in `races.txt` follows a 16-lap endurance course. The tank
starts full at six fuel ticks. The car must finish with at least one tick
and must drive on both compounds. Each time tick represents ten seconds.

## Race rules

Each input line has three decimal digits followed immediately by 1 to 16
forecast letters. The digits give tank capacity (1–6), grid fuel and minimum
finish fuel (both 0 through capacity). A final line feed is optional.

| Lap | Fuel used | Wear added | Soft time | Hard time | Pit loss |
| --- | ---: | ---: | ---: | ---: | ---: |
| G green | 2 | 1 | 90 + 2w | 94 + w | 21 |
| H hot | 3 | 2 | 97 + 2w | 96 + w | 21 |
| C caution | 1 | 1 | 130 | 130 | 6 |

Choose fresh tyres on the grid for free. Before each subsequent lap either
stay out or pay that lap's pit loss, fit fresh tyres of either compound and
add any whole number of fuel ticks that fit, including zero. Each added tick
costs two time ticks. Add the fuel carried after service to that lap's time.
Here w is wear after service and before driving. Soft tyres allow four wear
ticks and hard tyres six, inclusive. Fuel must cover the lap and wear must
remain legal through its end. There is no service after the last lap.

The program writes one record per input line. `E` means invalid input and
`N` means no legal finish. A finish starts with the following header and
includes one row per lap. Time and resources include the completed lap.
Tyres are 0 for soft and 1 for hard. Every row with pit equal to 1 is a stop.

```text
F time fastest_plan_count fuel wear tyre stop_count
lap pit tyre added fuel wear lap_time cumulative_time
```

For the opening race, start on softs. Pit before lap 2 for hard tyres and
two fuel ticks. Fit fresh softs before laps 5, 7, 10, 13 and 15, adding
5, 6, 5, 3 and 6 ticks respectively. For example, lap 2 starts with four
ticks left from lap 1. Service costs 6 + 4 under caution. The lap costs
10 + 130 + 6 = 146 including service, leaving five fuel and one wear tick.
The other 1,850-tick winner changes just the lap 7 fit to hard tyres.
Soft precedes hard, so the first strategy wins the tie.

## Optimality and bounds

For each lap the solver groups prefixes by fuel, wear, current tyre and
whether both tyres have been used. Any suffix legal after one prefix is
legal at the same extra cost after any other in that group. Keep the least
time, sum counts on ties and retain the first tied prefix in decision order.
At the finish filter by reserve and both compounds before combining groups.
Follow predecessor indices back to the grid to recover the decisions.

[Parsing](parse.vva) checks each record before the [optimizer](search.vva)
uses the [lap transition](lap.vva). The [simulator](simulate.vva) replays
only the decisions from the initial car to emit a lap trace. An independent
[Python check](classic.py) validates every trace and searches backward to
recover both opening winners.

Compare decisions from the grid forward. Soft precedes hard. Staying out
precedes a stop, then compare new compound and finally amount added in
ascending order. Each decision is a base-15 digit, with 0 for staying out,
1–7 for soft stops and 8–14 for hard stops. The grid digit is the tyre.
At most 2 × 15^15 sequences fit in a u64, as do their ranks. Each lap
retains at most 2 × 2 × 7 × 7 rows. The program streams one race at a time.

## Reproduce

From the repository root, export `VALVALIA_COMPILER` to the absolute path of
a released compiler with its matching sibling `library` directory. Use a
fresh output directory for each run. Execute the builds in order and wait
for each to succeed before the next command.

```sh
p=examples/programs/pitwindow
mkdir -p target
t=$(mktemp -d target/pitwindow.XXXXXXXX)
v="$VALVALIA_COMPILER"
lib="${v%/*}/library"
"$v" check "$p/main.vva" --no-store --library-dir "$lib"
rustc --edition=2021 -O "$p/reference.rs" -o "$t/reference"
"$v" ir "$p/main.vva" --no-store --library-dir "$lib" -o "$t/race.vvair"
"$v" build "$t/race.vvair" --no-store --library-dir "$lib" --grant input --grant out -o "$t/pitwindow"
python3 -B "$p/check.py" "$t"
python3 -B "$p/check.py" "$t" --bench
"$t/pitwindow" < "$p/races.txt"
```

The first command checks the source. The driver compares complete stdout,
stderr, exit status and an empty execution directory for Rust, the native executable and interpretation of the same IR.
Rust enumerates whole stints and all their legal endings. It explores every
strategy through four laps. For longer races it memoizes suffixes at stops
by next lap, fuel and compounds used. Old tyre wear is irrelevant there
because service always replaces the tyres.

The suite covers every valid race of one to three laps, fixed cases, malformed
lines and 64 seeded forecasts of 9–16 laps. A separate Python simulation
replays each winner. A negative control changes the first expected time by
one tick. The separate benchmark uses the first eight seeds and five launches
per route in alternating order. Measurements include process startup and, for the interpreter,
loading and checking IR. Compilation runs separately.
