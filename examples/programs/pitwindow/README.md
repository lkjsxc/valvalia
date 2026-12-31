# Pitwindow

Pitwindow chooses a fastest legal sequence of stops, replays a driven
prefix and replans after a forecast or pit change. It reads lines from
standard input and writes complete records to standard output. All times
and resources are integers. Run the [reproduction commands](#reproduce)
to build the planner and compare it with two independent searches.

The opening race in `races.txt` follows a 16-lap endurance course. The tank
starts full at six fuel ticks. The car must finish with at least one tick
and must drive on both compounds. Each time tick represents ten seconds.

## Race rules

A compact input line has three decimal digits followed immediately by 1 to 16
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
Tyres are 0 for soft and 1 for hard. Pit 0 stays out, 1 fits tyres
and 2 is an optional fuel-only stop described below.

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

## Starting partway through a race

The extended forms use exactly one ASCII space between fields. In the
following grammar, brackets mark optional groups. All modes take the
same race fields. Add the mode-specific fields last.

```text
race = capacity fuel reserve tyre wear used elapsed forecast open
       [limit [windows stop_cap [soft hard fuel_only]]]
P race
R race grid driven
A race
T race announcement forecast_2 open_2
D race grid original_events actual_events revised_forecast revised_open
M race
```

A plan can start with a measured fuel load and fitted tyres.

```text
P capacity fuel reserve tyre wear used elapsed forecast open
P 6 4 1 0 1 1 96 CHGGHCGHGGCCGHG 111111111111111
```

The second line starts after the first lap of the opening race. The time
column includes the 96 ticks already driven. Lap numbers and stop counts
start over at the beginning of the new plan. A pit marked 1 is available
before that lap, including the first one. A 0 closes it.

Use unsigned decimal without leading zeroes. Capacity, fuel and reserve
have the same bounds as on the grid. For fitted tyres use 0 or 1 with wear
from zero through that compound's limit. The used mask must include the
fitted tyre (soft bit 1, hard bit 2). Elapsed time is at most one billion
ticks. To start on the grid, use tyre 2, wear, mask and elapsed all zero
and a closed first pit. The forecast and availability must have the same
length through 64 laps. Use `- -` for an empty suffix. The finish predicate
then applies immediately. All records are limited to 1,024 bytes before LF.
An invalid state returns `E` before planning.

## Replaying service events

Replace `P` with `R` and append a grid selection and an event string.
Choose 0 or 1 on the grid. Use `-` for an already fitted car. Each event
drives one lap. A dot stays out, A through G fit softs with 0 through 6
units of fuel added, and H through N fit hards with 0 through 6 added.
Use `-` for no events. For example, `R 4 4 0 0 1 3 25 GGG 010 - .C.`
finishes at tick 334. The prefix result precedes the suffix plan.

```text
R laps fuel wear tyre used elapsed stops
I lap reason
```

A malformed script gives `E`. Otherwise the first illegal lap gives `I`
and stops processing that record. Check closure, stop cap, tank overflow,
stock, missing fuel, excessive wear and a missed window in that order. A valid prefix can still leave
no legal finish. [Cut checks](replay.py) replay both pieces at every
boundary of the opening race and 100 seeded races.

## Limits and exact counts

The extended record can add a frontier limit after `open` and before any
replay fields. Choose 1 through 4,096 states per layer. The default is
4,096. If another distinct state would exceed the limit, the answer is
`B`. No state is silently pruned. The two free grid choices also count.
An optimal count larger than 18,446,744,073,709,551,615 is printed as
`overflow` in the usual finish header. The selected plan and time remain
exact. A faster path replaces an overflowing slower count.

## Service rules

Append the state limit, service windows and a stop cap as a group before
any replay fields. Windows use one character per lap, or `-` for zero
laps. Each contiguous run of the same nonzero label (1 or 2) requires at
least one stop. A zero is unrestricted. Adjacent runs with different
labels are different obligations. For example, `112` requires a stop on
lap 1 or 2 and another on lap 3. A closed pit remains closed even on the
last chance. The inclusive stop cap is 0 through 64. It applies to the
prefix and suffix together. A replay can fail with `stops` at an excess
stop or `window` at the end of an unfulfilled interval.

```text
R 3 3 0 2 0 0 0 GCC 010 4096 011 1 0 .I
```

Here the lap 2 service satisfies the window, so the suffix can stay out
despite the closure on lap 3. [Service cases](windows.py) compare 300
seeded races with enumeration that filters obligations after the finish.

## Tyre stock and fuel-only service

After the stop cap, three optional fields give fresh soft sets, fresh hard
sets and a fuel-only switch (0 off, 1 on). Each count is 0 through 64 or
`-` for unlimited. These are spare sets. The grid set or the set already
on the car is separate. A fit uses one spare of the selected compound,
even when unchanged. A fit with none left fails replay with `stock`.
With this group present, append both remaining counts to each `R`, `F`
and lap row. Omitting it means unlimited spares and the switch off.

Pit 2 keeps the current tyres, adds 1 through 6 fuel ticks within tank
capacity and leaves wear and stock untouched before driving. Replay uses
O through T for those amounts. Its base loss is 2 under caution or 17
otherwise. Add the usual two ticks per unit. Either type of service
counts toward both windows and the stop cap. A tie prefers staying out,
then a fit (soft before hard), then fuel only. Within a type and compound
prefer less added fuel. Decisions are compared from the grid forward.

```text
P 2 0 0 0 2 3 0 G 1 4096 1 1 0 0 1
P 3 3 0 0 4 1 0 H 1 4096 0 1 0 1 1
```

The first example forces a fuel-only stop and finishes at tick 117.
The second needs a hard set to make the hot lap, finishing at tick 120.
[Stock checks](inventory.py) independently replay the selected laps
and compare 64 pairs with and without explicit unlimited stocks.

## Choosing a stop count

Use the `P` fields with `A` instead of `P` to ask for alternatives. Start
at the requested reserve and include every higher reserve up to tank
capacity. For each reserve, print the fastest feasible plan for each
exact number of stops. Rows are in increasing reserve, then stop count.

```text
A rows
reserve stops keep time count fuel wear tyre initial_tyre events [soft hard]
```

For a given reserve, keep = 1 marks the nondominated answers. Their
times strictly improve as stops increase. A row with keep = 0 has a
faster or equally fast alternative with fewer stops. The multiplicity
and first witness include ties across final resources. The initial
tyre and events identify the whole plan, even for an empty race.
With no rows, return `N`. The same layer and count limits apply. In
this mode the layer always distinguishes exact stop counts. At most
7 × 65 rows can be returned.

```text
A 4 0 0 1 0 3 0 CCCC 1111 4096 0000 4 0 0 1
```

At zero reserve, one stop takes 540 ticks and two stops take 538.
Both survive. [Exhaustive alternatives](alternatives.py) check reserve
monotonicity, replay every row and count paths reaching equal states.

## Two possible forecasts

Use `T` with the `P` fields, then the announcement lap, a second forecast
and its pit availability. Choose 1 through the number of laps plus one.
Both branches must have the same length and agree before the announcement.
The grid tyre is always shared. All decisions before the announcement
are shared, including any service. The driver learns the branch before
service on the announced lap.

```text
T 4 0 0 0 0 3 0 CC 10 2 CH 10
```

With the first stop fixed before the announcement, the driver must
carry four units for a possible hot lap. This costs 281 ticks in the
slower branch. Advance knowledge would give 273 ticks there.

```text
T worst_time summed_times fastest_policy_count initial_tyre
1 time fuel wear tyre stops events [soft hard]
2 time fuel wear tyre stops events [soft hard]
```

Minimize the worse finish time, then the sum. Choose among tied policies
by grid, first path, then second path in ordinary decision order. Count
tied prefixes once each, multiplied by both suffix multiplicities. When
both forecasts and pit masks agree throughout, use one plan and its count.
For a given prefix state, slower suffixes cannot improve either objective.
The solver keeps the prefix layer and searches each branch in turn from
each surviving state. This takes up to two suffix searches per prefix
state. The state limit applies to each layer. Any exhaustion gives `B`.
With no policy completing both branches, return `N`.

[Pair controls](pairs.py) independently join complete paths by their
shared decisions. They check 60 seeded pairs and the single-plan rule.

## Replanning after an interruption

Use `D` with the original `P` fields. Append the grid selection as for
`R`, the original complete plan, the actual events already driven, and
the full revised forecast and pit availability. The first part of those
revised strings describes observed conditions. The rest describes the
new outlook. The original plan must be legal all the way to a finish.
The driver can have taken different legal actions. The measured prefix
is fixed, including services, inventory and window obligations.

```text
D 3 3 0 2 0 0 0 GCC 010 4096 011 1 0 1 1 0 .I. . CCC 010
```

Here lap 1 ran under caution. At the cut the car is 40 ticks later and
has one more fuel tick than planned. It now needs only the hard fit
before lap 2. The new finish is at tick 402.

```text
D cut initial_tyre original_finish original_events actual_events
P elapsed fuel wear tyre used stops pending [soft hard]
R elapsed fuel wear tyre used stops pending [soft hard]
X elapsed_delta fuel_delta wear_delta stops_delta [soft_delta hard_delta]
```

Rows P and R report planned and actual resources at the cut. Pending
is 1 for an active interval still needing a stop. Deltas are actual
minus planned. An unlimited stock has delta `-`. The ordinary suffix
answer follows, including `N` or `B` when applicable. Invalid syntax
gives `E`. The first illegal transition gives `I`. Check the original
plan first, prefixing its reasons with `planned-`, including
`planned-finish` for missing a final requirement.

[Interruption tests](interrupt.py) check every boundary of 80 seeded
races, including drivers who departed from the original plan. They
compare each continuation with a separate replay and exhaustive plans.

## Profile and race book

Use `M` with the `P` fields to print the layer profile before the
ordinary answer. On budget exhaustion the answer is just `B`.

```text
M laps limit peak_layer peak_live packed_bytes size_0 ... size_laps
```

Layer zero includes the starting state or both free grid choices.
Peak live rows are the largest sum of adjacent occupied layers, or the
initial layer alone for a zero-lap input. Packed bytes measure the
six-word decision arrays in those rows. This excludes spare vector
capacity, the rest of each state, the index and output buffers.

The [race book](audit.py) uses seeds 90000–90095, 32 races each at
16, 32 and 64 laps. Each race has two complete forecasts and a declared
limit of 12, 16 or 24 states per layer. Cases include one scarce spare,
paired laps across a closure, fuel-only stints under heat and a changed
pit schedule. Each JSON line stores six ordered inputs and replies,
covering both profiled plans, the shared policy, its two complete
replays and a replan from the common prefix. A [backward Python
search](oracle.py) recomputes winners, counts and layer sizes. The audit
rejects a changed intermediate stock and a different equally fast
opening fit with every resource and lap time recomputed.

## Optimality and bounds

For each lap the solver groups prefixes by fuel, wear, current tyre and
whether both tyres have been used. Include the outstanding obligation
for the current interval and the number of stops when the cap can bind.
Include both remaining finite stocks. These extra states use a sparse index. Any suffix legal after one prefix is
legal at the same extra cost after any other in that group. Keep the least
time, sum counts on ties and retain the first tied prefix in decision order.
At the finish filter by reserve and both compounds before combining groups.
Retain only the current and next layer. Each live state carries a
[packed path](path.vva) of six 64-bit words. Five bits encode the grid or
one action, so the entire 64-lap witness fits. Compare words in order
using the high digits first, then unpack the winning decisions.

[Parsing](parse.vva) checks each record before the [optimizer](search.vva)
uses the [lap transition](lap.vva). The [simulator](simulate.vva) replays
only the decisions from the initial car to emit a lap trace. An independent
[Python check](classic.py) validates every trace and searches backward to
recover both opening winners.

The compact format still permits at most two grid
choices and 15 decisions on each of 15 further laps, so its counts fit in
a u64. Each ordinary layer has at most 2 × 2 × 7 × 7 resource states.

## Reproduce

From the repository root, export `VALVALIA_COMPILER` to the absolute path of
a compatible compiler with its matching sibling `library` directory. Use a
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
python3 -B "$p/audit.py" "$t/race-book.jsonl"
python3 -B "$p/check.py" "$t" --bench
"$t/pitwindow" < "$p/races.txt"
```

The full check writes `race-book.jsonl` only after the three routes agree.
Use `--book` with `check.py` for just those 576 records, or run `audit.py`
on an existing book without a compiler. The driver compares complete
stdout, stderr, exit status and an empty working directory for Rust,
native code and interpretation of the same IR. It preserves byte order,
line endings and the final record without a newline. The per-process
timeout defaults to 900 seconds. Set `PITWINDOW_TIMEOUT` to change it.

Rust expands whole stints forward, landing in the layer at each possible
stint end. Only a service can start another stint. It keeps exact
[decimal integers](count.rs) and maps to the output limit at the end.
[Short controls](frontier.py) enumerate whole legal plans independently
for all forecasts through four laps on twelve initial conditions. A
one-unit tank and successive cautions give 2^64 equally fast plans, or
2^64 − 1 if the car must still use the other compound.

The suite covers every valid race of one to three laps, fixed cases, malformed
lines and 64 seeded forecasts of 9–16 laps. A separate Python simulation
replays each winner. A negative control changes the first expected time by
one tick. The separate benchmark uses the first eight seeds and five launches
per route in alternating order. Measurements include process startup
and, for the interpreter, loading and checking IR. Compilation runs
separately.

[State fixtures](scenarios.py) translate all 5,494 valid old cases and
require identical bytes. They check both neighbours of each input limit
and enumerate every legal path in the small controls. They retain the
old 15, 16 and 17 lap boundary cases. The 17-lap extended row is now
valid and infeasible. Compact records still reject 17 laps.
