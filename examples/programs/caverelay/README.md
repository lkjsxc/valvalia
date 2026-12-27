# Cave Relay

Run a mission from the repository root with a built valvalia compiler.

```sh
export VALVALIA_COMPILER=target/valvalia
game=examples/programs/caverelay
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/main.vva" --engine interpreter --grant input --grant out --grant threads=1 < "$game/fixtures/demo.txt"
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B "$game/check.py" "$engine" --through 4
done
```

The game reads whitespace-separated UTF-8 records, one per line. Empty lines
are ignored. A line holds at most 1024 bytes before LF. Numbers use unsigned
decimal notation. Invalid input emits `E verb field reason` with a zero-based
field index counting the verb and leaves the session unchanged.

* `M width height limit posA chargeA posB chargeB tiles ore` starts a mission.
  Each side is 1–10, time 1–40, charge 0–12. Cells start at zero in row-major
  order. Each of the last two fields contains one digit per cell. Tile 0 is
  floor, 1 wall, 2 exit, 3 pad, 4 unstable, 5 and 7 plates, 6 and 8 their respective
  gates. Ore is 1 for a single loose load, 0 for none.
  Require two distinct walkable starts, an exit and some ore.
* `S` repeats the state. The same record follows M. Its fields are
  `S tick status delivered posA chargeA loadA posB chargeB loadB overlay energy`.
  Each robot holds zero or one load. Overlay bit 0 marks loose ore. Energy
  sums both charges. Status 0 continues, 1 wins, 2 runs out of time.
* `L` lists individual orders in ascending order for A then B, separated
  by `/`. An occupied target is possible if the other robot departs.
* `T a b` commits both orders and returns `T a b accepted` followed by S and
  its fields. Accepted bits 0 and 1 identify successful orders for A and B.
  Order 0 waits, 1–4 step north, east, south or west, 5 takes and 6 drops.
  Taking requires empty hands. Drop on an exit delivers, elsewhere the cell
  must have room. Deliver everything by the last tick to win.

A successful step spends one charge. Block swaps, shared targets and entry
into a stationary robot. Following works. An impossible action fails for free
and still uses the turn. Invalid order numbers reject the entire command.

Each plate and its gate occur once each or both are absent. Occupancy
at tick start opens a gate for entry. A robot may always leave a closed gate.
Order 7 sends one charge if the robots start orthogonally adjacent and the
recipient has capacity. Opposite transfers can cancel. Receipts follow action
costs, then waiting on a pad adds up to two charge.

Orders 8–11 prop one neighboring unstable tile in the same direction order
as steps. A wins competing props. Each successful prop costs one charge
and persists (overlay bit 1). After props, each vacated, unbraced unstable
tile collapses to impassable rubble (overlay 4), destroying loose ore.
Check burial of a follower (status 3), lost ore (4), win, then timeout.

## Campaign and recordings

`C 1`, `C 2` and `C 3` open the levels in [campaign.vva](campaign.vva).
On the first strip A must retrieve the leftmost cargo and B must reach
the rightmost exit. They cannot swap places, so drop and take on different
turns at an intermediate cell. The second level needs both plate timings.
On the third, recharge A and send power to B. Pipe
[the campaign](fixtures/campaign.txt) using the demo command to play all three.

* `P` exports a compact replay command `R trackA trackB`. R replaces play
  from the start of this level. Each track has one character per tick,
  0–9, a for 10 and b for 11. Use `-` twice for a fresh start. Both tracks
  must be the same length. Reject orders after any terminal state.
* `U n` discards the last n ticks, including failures, and returns S.
  Rewind up to the whole history (40 ticks). The next T starts a branch.
  `F tick` inspects the state at tick 0 through the current tick without
  rewinding.
* `Q` returns `Q deliveries turns remaining-energy`. More deliveries lead,
  then fewer turns, then more energy. `J trackA trackB` compares another
  recording on this level without committing it. The reply contains J, first
  differing order tick, first differing state tick (0 for equality, a missing
  suffix differs on its first tick), score leader (0 tie, 1 current, 2 other)
  and the other Q record.
* `V` emits a complete load command `D <nine M fields> trackA trackB <S record>`.
  D validates the level, replays from tick zero and compares every S field
  before resuming. The format checks internal consistency. Anyone can supply
  another consistent mission and recording. No file grants are required.

## Inspect and change a turn

Use `A a b` for a preview, or `Y tick` for a recorded tick from 1 onward.
Both reply with the following fields and the resulting S record, leaving
the playhead in place.

```text
A a b reasonA reasonB openBefore openAfter padGainA padGainB collapses lostOre
```

Gate bits 0 and 1 correspond to plates 5 and 7. Gains exclude transfers.
Reason 0 means success. The first applicable local failure wins before
joint movement and prop conflicts are considered.

| Code | Failure | Code | Failure |
| --- | --- | --- | --- |
| 1 | No charge | 10 | Partner out of reach |
| 2 | Outside the board | 11 | Partner full |
| 3 | Wall | 12 | Stable prop target |
| 4 | Rubble | 13 | Already braced |
| 5 | Closed gate | 14 | Same destination |
| 6 | Hands full | 15 | Swap |
| 7 | No ore | 16 | Occupant stayed |
| 8 | Hands empty | 17 | Other prop won |
| 9 | Cache occupied | | |

* `X tick a b` replaces one recorded pair, keeping later orders. `W trackA
  trackB` appends nonempty tracks. Both return S. If either edit would
  continue past the end of play, the original recording stays intact.
* `Z` rebuilds accounts from the recording. Its reply is `Z accountA /
  accountB / collapses lostOre`. Each account gives waits, steps, props,
  transfers sent, pad charge received, loads taken, loads cached, deliveries
  and failed orders. The reconstruction checks energy and cargo after each
  tick, including ore lost in a collapse.

## Tactical search

`H depth budget` explores one to three turns starting at the current state.
The budget is 0–16384 simulated order pairs, excluding the initial board and
subsequent verification replays. At each node try the product of the two L
lists, including possible conflicts. Stop at the horizon or a terminal state.
Wins outrank live states, then losses follow. Within a tier, apply Q and
finally the lexicographically smallest sequence of numeric (A, B) pairs.

Optionally add two tracks of exactly the requested depth, with `?` for
uncommitted positions. Only matching legal intents are explored. Reaching
a terminal state ends the track immediately. An unplayable prefix without
a terminal result contributes no leaf.

* `I nodes` means the budget ran out before every branch was resolved.
* `N nodes` means a complete search found no compatible plan.
* `H nodes leaves trackA trackB accepted cellA tileA cellB tileB` followed
  by S gives the winning plan under that ranking. The mask and both targets
  describe the last pair. Steps and props target a neighbor. Other orders
  refer to the acting robot's own tile. Targets reflect intent even on a
  collision. The engine replays the selected tracks before returning S.
  Apply them with W to advance play.
* `B` takes the same arguments. On completion with plans it returns
  `B nodes leaves openings` followed by a slash-delimited group for each
  first pair with at least one continuation, in numeric command order.
  Each group starts with the decisive criterion against the overall winner
  (0 winner, 1 tier, 2 deliveries, 3 turns, 4 energy, 5 command order),
  the number of continuations tied for best score and tier in that group,
  and five leaf counts in status order 0–4. Then come its own best witness
  fields from trackA through the S record.

For example, load the third mission, look for a way to support B's first
three orders, play it, then finish the remaining moves.

```text
C 3
H 3 100 ?77 5?2
W 077 502
H 2 100 00 26
W 00 26
P
V
```

## Implementation and checks

The game needs stdin, stdout and a thread budget. No storage access is
used. [Rules](rules.vva) generate live intents for both robots using the
[implementations](legal.vva). [Search](search.vva) splits the first pairs
in half, gives each arm its own score slice and returns nested ordered maps
whose candidates still borrow mission tiles. An unused quota can finish
the other stack after the join. Each simulated edge is counted once.
[Ranking](ranking.vva) filters and copies tied candidates, then calls the
mission's [captured comparator](scoring.vva) outside parallel code.
[Advice](advice.vva) replays the chosen plans after dropping the search tree.
[Field errors](fields.vva) convert through From and `?` in the scenario,
orders, campaign, history and advice parsers.

The cumulative checks accept `--through 1` (rescue), 2 (terrain), 3
(campaign) or 4 (advice and turn explanations). They hash the compiler and
source files to reuse locally emitted valvalia IR under `target/caverelay`.
Use a trusted local target directory. Set `VALVALIA_CAVERELAY_TIMEOUT`
to change the 60-second deadline for each compiler process.

The [model](oracle.py) copies the board and enumerates mutually feasible
destinations. A scratch mutation forbids following and must fail for the
exact positions and charge. The [advice oracle](advice_check.py) explores
in reverse command order at each depth and compares witnesses, alternatives,
counts and cutoffs at thread widths 1 and 2. A [passing control](fixtures/score.vva)
writes disjoint slices. Adding an indirect stdout write to its authority-free
verifier must fail with E_AUTHORITY. Ordinary Rust or C type checking imposes
no such host ceiling. The ceiling alone cannot establish the game rules.

## Season packs

Run the seven [practice tracks](fixtures/season.txt) with the [pack](fixtures/pack).

```sh
game=examples/programs/caverelay
mkdir -p target
store=$(mktemp -d target/season.XXXXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/season.vva" --engine interpreter --grant store="$store" --grant levels="$game/fixtures" --grant threads=1 --grant input --grant out < "$game/fixtures/season.txt"
```

The season reads one UTF-8 batch through EOF (32768 bytes maximum).
`play ID trackA trackB` practices any level independently of progress.
It returns the initial state, each T record and Q. The ReadDirectory
grant supplies one UTF-8 file named `pack` (8192 bytes maximum).
The first line is `relay1`. Follow with 1–16 lines of
`ID name prerequisite objective budget M ...`. IDs are unique integers
1–9999, names are 1–24 ASCII letters or digits. Zero means no prerequisite.
Forward references work. Missing parents and cycles reject the whole pack.
Objective is the number of loads to deliver and must match all starting ore.
Budget is `-` or a positive replacement for the M limit up to that limit.
Run the cumulative check above with `--through 5` to include pack replay.

### Shortest wins

`plan ID prefixA prefixB depth frontier visited patternA patternB` asks
for a winning continuation of a live recording. For example,
`plan 66 - - 6 128 512 ?????? 000000` keeps B still. Patterns are exactly
1–40 orders long matching depth with `?` wildcards. As in H, use only
individually legal intents. Breadth-first expansion in numeric pair order
keeps the first path to each S record within this request. Return
`win suffixA suffixB S ...` at the first victory or `none count` after
all compatible paths end or reach depth. Only expanded or queued live
positions count. A pending queue limit (0–1024) or visited limit (0–4096)
that prevents insertion gives `cut count` without an answer.
The stage 6 check also substitutes a foreign arena at the generic
[reconstruction call](route.vva) and expects E_BRAND.

### Planning checkpoints

Use a private Directory as `store` separate from the pack.
Replace `plan` by `pause` and append an expansion count (0–4096).
If a live frontier remains there, `paused expanded visited` confirms
atomic publication of `frontier`. Otherwise return the search result,
leaving the file untouched. Repeat the original plan fields with
`resume` to continue in a new process.

```text
pause 11 5 0 3 64 100 ?26 ?00 1
resume 11 5 0 3 64 100 ?26 ?00
```

The file (at most 1 MiB) holds the queue head, frontier1 rule version,
byte-counted pack, request fields, starting S, then parent indices,
orders and S for every discovered node and the end count. Resume
regenerates the consumed prefix in a fresh arena and compares every byte
before using the rebuilt queue. This costs another prefix search and
does not authenticate the writer. Each expansion uses two host-free
`par` arms over borrowed intent rows and concatenates their results in
order. The stage 7 check crosses thread widths 1 and 2 at three cuts.
Width permits scheduling and says nothing about actual overlap.

## Partner sessions

[duo.vva](duo.vva) takes two Unix-connected Files, a private reconnect
Directory, the pack, a monotonic clock, readiness and stdout for fatal
errors. The two peers listen at absolute paths `$links/a` and `$links/b`
before launch and keep listening for replacement connections. The stage 8
[peer driver](duo_check.py) runs both sides and an attempt-blind mutation.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/duo.vva" --engine interpreter --grant levels="$game/fixtures" --grant links="$links" --grant a="unix:$links/a" --grant b="unix:$links/b" --grant clock --grant ready --grant out
```

Use one UTF-8 line per message, at most 96 bytes before LF. Wait for
the sender's reply before sending again. A sends `join ID` first.
`order attempt robot tick action` uses robot 0 for A or 1 for B, attempt
and tick starting at 1. The first order gets `await robot`, the second
gets T. Pending duplicates get `duplicate`, conflicts and stale orders
get E. `sync` and join return attempt, pending mask, tracks, S and next
tick. A can send `rewind attempt tick` to keep that prefix, clear both
slots and increment the attempt. Reply is `rewound` followed by sync data.
Either sends `quit` for `closed`. EOF drops any incomplete frame and
reconnects the same seat with `connected`. Use sync to recover accepted
orders. Four reconnects and 256 messages total. A 30-second monotonic
deadline from start or last tick change cancels the session, as do transport
errors including blocked writes. Both seats start in manual mode.

## Persistent season

Use the season grants above. Run [the season demo](fixtures/history.txt)
with a fresh store. A new process with the same pack and store can
repeat `audit` to see the unlocked levels followed by all replay traces.

* `begin` creates a campaign if none exists. The open list follows pack
  order. A win opens direct successors, a live or lost attempt never does.
* `record attempt ID trackA trackB` appends a replay of an unlocked
  mission. Attempt numbers run from 1 to 32 in order. Past entries
  remain available, including live prefixes. Recover an interrupted play
  by taking the tracks from the attempt record or reusing them as planner
  prefixes. Save a continuation under the next number.
* `show attempt` returns the attempt number and mission ID, then initial
  state, every tick with its acceptance mask, and final Q. `audit`
  replays all attempts. Each read validates the entire file first.

The canonical UTF-8 `campaign` file (at most 32768 bytes) begins with
`season1 packBytes`, LF, exact pack bytes and LF. Each record command
is followed on the same line by S and Q. The last line lists open IDs.
Every command, state, score and unlock is regenerated before acceptance.
The file detects inconsistent edits but carries no proof of authorship.
The lock holder stages a private file named `pending`, syncs, renames
and syncs the directory. An abandoned pending file is ignored and
replaced on the next write. A final sync failure means the new name may
already be visible. Stage 9 checks restoration, staging failures, alternate
runs, terminal priority, score and pack substitution and the history limit.

### Standings

`export data1` rechecks the campaign and creates a new directory
`data1` under the store. Choose an unused ASCII alphanumeric name starting
with `data`, up to 24 bytes. Read only completed exports. On failure
discard the incomplete dataset. The headerless `missions.csv` contains
ID, name, prerequisite, objective and budget. `attempts.csv` contains
attempt ID, mission, status, deliveries, ticks and energy. Only name is
text. The last published file is Row Query's typed `schema`.

The stage 10 [integration check](audit_check.py) needs local Git object
`f0d4145a9baacc1a90f8d456ef95d53c929040bb` and tar. It extracts Row
Query and its notices under target, runs that revision on the selected
engine with `--grant tables="$store" --grant input --grant out --grant
threads=2` and compares ordered results with in-memory SQLite. To
inspect the count of attempts including unplayed missions, send this
tab-separated line to Row Query after export.

```text
data1	split-hash	SELECT m.id AS mid, COUNT(a.id) AS plays FROM missions m LEFT JOIN attempts a ON m.id=a.mission GROUP BY m.id ORDER BY mid
```

### Branch editing

The season editor appends to the same 32-entry history. Originals survive.
A successful edit returns the new attempt trace. Invalid edits or orders
past a terminal result leave the file alone.

* `patch next base seat tick symbols` overwrites one robot's track from
  a one-based tick. Choose seat 0 or 1 and stay within the original length.
* `branch next base n suffixA suffixB` keeps the first n pairs and replaces
  both tails. Two dashes trim a recording.
* `splice next left right` uses A from left and B from right. Require
  equal lengths and a common mission.
* `compare left right` requires a common mission. It gives leader
  (0 tied, 1 left, 2 right), common prefix length, state at the split
  and both traces. Rank by win, live, loss, then Q. The stage 11 check
  compares all four operations with independent replays.

### Seeded challenges

`challenge seed visited` selects one of 36 corridor candidates (0–35)
varying length, direction, charge and unstable ground. A wall keeps B
apart. The planner searches both tracks freely using frontier 1024
and visited 0–4096. A cutoff proves nothing. `rejected seed` means no
win at the proposed depth. Acceptance requires a winning replay at the
limit and another exhaustive search finding none one turn earlier.
The reply gives the seed and shorter search result, then M, R and a
full trace. Feed M and R to the original game to repeat the win.

```sh
for engine in interpreter native; do
  VALVALIA_CAVERELAY_TIMEOUT=600 nice -n 19 ionice -c 3 python3 -B "$game/check.py" "$engine" --through 12
done
```

The cumulative suite includes all earlier controls. Stage 12 samples
four seeds including both endpoints, checks a cutoff and rejects 36.

### Complete season demo

After both orders resolve, either peer may send `submit next` (1–32).
With no outstanding order the reply is a complete record command.
Use the same pack for play and recording. The receiving season verifies
the slot and prerequisites and replays the tracks on its own level.
A submission transfers orders only. It cannot certify their origin.

Run [the complete season](fixtures/full.txt) in a fresh private directory.
The stage 12 driver gets its first record from two actual Unix peers,
then checks all seven victories and the full stored history.

```sh
mkdir -p target
game=examples/programs/caverelay
store=$(mktemp -d target/season.XXXXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/season.vva" --engine native --grant levels="$game/fixtures" --grant store="$store" --grant threads=2 --grant input --grant out < "$game/fixtures/full.txt"
```

### Deadline order

A complete frame takes effect at the monotonic sample on its LF.
A sample at or beyond the deadline cancels before parsing, even if the
socket was ready earlier. Partial data, reconnect and a same-tick rewind
do not extend the deadline. A tick change starts 30 seconds from that
sample. Stage 13 substitutes only the completion clock in a scratch copy
and drives both private sockets across the boundary by one nanosecond.

### Recovering a session

With the same duo grants, A may start with `host ID` in a fresh private
links directory, or `resume ID` after either peer loses its reply.
Keep the campaign in a separate directory. One server holds an exclusive
advisory lock on `turn.lock` until exit. A fresh host refuses an existing
turn file. Ordinary `join` keeps the snapshot in memory.

The [turn journal](journal.vva) replaces `turn` before replying to an
accepted order or rewind. The turn1 header binds ID, pack length and
exact pack bytes. The pending record stores A and B (12 means absent),
rewind tick and complete sync record. Resume replays the tracks and
compares the entire canonical file (16384 bytes maximum). The deadline
starts anew. A timeout ends the connection and leaves saved orders
available to the next session. Neither mode authenticates the peers.

After losing a T reply, send `receipt attempt robot tick action` for
your own committed order on this attempt after its rewind tick.
The reply repeats T without advancing. Ordinary stale orders still fail.
A rewind at attempt 257 refuses further increments. Stage 14 checks
process restarts and a one-line mutation that forgets pending A.

### Preview a splice

In season, `slice ID A B C D keep skip` checks both supplied pairs of
tracks in full. Keep the first `keep` turns of A/B, append C/D after
`skip` turns and replay again. A suffix after victory fails even if
each input is valid. The result gives the first one-based order difference
from A/B (zero for identical, first missing tick for truncation), Q and
a fresh partner sync record. Nothing is saved. Stage 15 covers six
valid combinations and six refusals.

### Explicit fallback

A peer can send `delegate attempt robot ranks` for itself. Supply 12
symbols in action order, each a priority (0 best through b worst) or
x to exclude. The reply is `armed`. A dash clears it and returns
`manual`. The policy lasts through reconnects until rewind or exit.

At timeout the connection still ends. With exactly one pending order
and permission from the missing seat, the server tries only pairs with
both acceptance bits set. Lowest rank wins, then lowest action. Success
emits `fallback T ...` on server stdout and persists the turn for
a hosted game. Otherwise timeout leaves the pending order alone.
Stage 16 checks a human arriving one nanosecond early and at expiry.

### Paired search

Use the season `plan` fields with `duet` or `serial`. Alternate the
first available pairs between two independent breadth-first searches,
each with the full supplied limits. A cutoff on either side yields
`cut`. Two exhausted sides give `none`. Otherwise choose the shortest
win and break ties by numeric (A, B) order at the first differing turn.
Each arm returns one bounded result at the join. No work passes between
arms. Stage 17 compares serial execution and both permitted widths with
the joint-action oracle.

### Larger checkpoints

`segment` and `continue` use the pause and resume fields with frontier
up to 2048, visited and expansion count up to 8192, file up to 2 MiB.
They share the same frontier filename. The frontier2 header names relay1
rules and a page size of 16. Each subsequent page starts with its index.
Parent offsets remain global. Continue compares every byte after rebuilding
the entire prefix and reports `repeated count` before the answer.
All pages stay in memory. Stage 18 changes an earlier parent, page, rule,
budget and same-size pack independently and checks the enlarged limits.

### Campaign writers

Every season command takes a nonblocking exclusive lock on the same
`season.lock` inode before reading or publishing. Keep this file in place.
A busy lock gives `E disk 0 busy`. After a process exits its lock is
released. `generation` validates the campaign and returns the number of
immutable attempts. A writer that observed generation g must submit
attempt g+1. After a stale sequence rejection, read the new history
before explicitly choosing another number. Stage 19 stops a process
while it owns the lock and checks contention, recovery and both scores.

### Interrupted publication

`recover` validates the campaign, discards an abandoned staging file
under the writer lock and returns the generation. Duo `resume` also
cleans staging after validation. Keep the stores private and separate.
Assume a local filesystem with advisory locks, atomic same-directory
rename, durable file sync and durable directory sync. A reader sees
the old name until rename, then the new one. Before directory sync a
crash can lose the rename. A failed final sync leaves durability unknown.
Reopen and verify before retrying.

Stage 20 uses real process stops in a scratch build at all eight
boundaries from before cleanup through successful directory sync.
A second model discards unsynced bytes and name changes, starting
from a durable old file. These two outcomes do not cover media damage,
filesystem bugs or physical power-loss testing.

### Challenge exchange

Season `bundle 6 10 35` writes `relay.zip` with one generated mission
and verified R per seed. Give 1–8 distinct feasible seeds. `admit` checks
the entire archive before publishing `challenges` and returning the play
commands. Use a copy of challenges as the pack in a fresh levels directory.
A failed validation leaves an earlier admission intact.

Only canonical ZIP_STORED is accepted (8192 bytes total). Each
`sN.txt` holds `seed N`, M and R with LF, at most 512 bytes. Use ZIP
version 20, Unix creator, date 1980-01-01 at midnight, external attributes
0600 shifted left 16, no extras, comments or flags. Both header sets and
the end record must match a fresh encoding. Names never become paths.
CRC-32 checks accidental damage. Stage 21 uses Python zipfile both ways
and tests truncation, duplicate names, damage and a late losing witness.

### Resumed league

`league` ranks all attempts by Q across missions. More deliveries,
then fewer ticks, then more energy win. Equal scores share a place
and appear by attempt number. The next place skips the tied entries.
Stage 22 gets the first win from two private peers across a timeout,
resume and receipt replay. It compares all ranks and score groups with
SQLite and the pinned Row Query.

Run the [league batch](fixtures/league.txt) in a fresh store after
admitting the three seeds. Keep the generated pack separate from store.

```sh
mkdir -p target
game=examples/programs/caverelay
store=$(mktemp -d target/league.XXXXXXXX)
levels=$(mktemp -d target/levels.XXXXXXXX)
season_run() {
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/season.vva" --engine native --grant levels="$1" --grant store="$store" --grant threads=2 --grant input --grant out
}
printf 'bundle 6 10 35\nadmit\n' | season_run "$game/fixtures"
cp "$store/challenges" "$levels/pack"
season_run "$levels" < "$game/fixtures/league.txt"
```

### Replay a bracket

`bracket seed IDs...` rotates 2, 4, 8 or 16 distinct saved attempt
numbers to the left by seed modulo field size (seed 0–65535). Pair
neighbors and advance the Q winner. A tie advances the smaller ID.
Each match records round, both IDs, lead (0 tie, 1 left, 2 right)
and winner. `redraw` recomputes the latest draw and requires the
entire draw1 file including the campaign to agree. A later append
therefore needs a new draw. Stage 23 reopens three sizes and tests
a changed champion.

### Partial campaign transfer

Place a stable copy of another season's pack and history in store as
`guest.pack` and `guest.campaign`. Use `import generation attempt ID ...`
with one to eight distinct guest attempts, each followed by its
destination mission ID. The full guest file must validate. Names, IDs
and prerequisites can differ. Effective board, starts, cargo and turn
budget must match. Each new attempt must unlock in the given order.
A single publication commits the batch. The reply maps guest attempts
to new local numbers. Stage 24 uses [another pack](fixtures/guest.pack)
to test remapping, mismatched terrain and late refusal.

Run every stage on both engines from the repository root. For a focused check
replace `--through 49` with `--stage N`. Each stage includes the three frozen
rescue cases `rescue/no-mission`, `rescue/demo-start` and `rescue/limit40`
plus its own groups and controls. Stage 25 checks exact inventories and
deliberately omits journal to verify that accounting rejects the run.

```sh
for engine in interpreter native; do
  VALVALIA_CAVERELAY_TIMEOUT=600 nice -n 19 ionice -c 3 python3 -B examples/programs/caverelay/check.py "$engine" --through 49
done
```

### Resolving failed sync

A failed file sync returns `E disk 0 sync` and leaves the old turn in
place. A failed directory sync after rename returns `E disk 0 uncertain`.
Neither sends a receipt. Resume validates the visible image, removes stale
staging and syncs the directory again before reporting status. Retry the
missing order only if its tick is still pending. Otherwise request its
receipt. Stage 26 substitutes an I/O error at each sync call in a private
build and catches a premature reply before reopening. This simulates
errors separately from the stage 20 interruption and loss model.

Stage 27 cuts the second turn before delivery using a direct return
conditional on the borrowed order row. The unconditional substitution
still causes E_BORROW at the earlier shared read. Both the cut and the
normal path must reopen the same turn and return the same receipt.

### Ties across pages

Season `league offset count` accepts 0–32 for each argument and keeps the
whole league size in its header. Equal scores share a competition rank
and retain source order. Stage 28 exports nine attempts, runs a winning
rows query through Row Query at `394a50339cc6136dc472e6f3316dfa807c227b21`
and compares both consumers with SQLite on one-row pages. The checker
archives the peer, LICENSE and NOTICE locally, adds a [second entry](fixtures/query_rank.vva)
with only a read grant on the export and stdout, and verifies the shared
[ranking module](ranked.vva) byte for byte. The earlier peer pin stays in use.

A fifth `delegate` field optionally sets a reserve of 0–12. Each stored
choice checks the robot's charge after resolution, including transfers
and pad gain. With no reserve the floor is zero. Stage 29 arms both
partners and checks a tie, a last-unit rescue and a blocked transfer.

Season `expand 11 - - 2` borrows the replayed board and stops after two
legal intent pairs. A planner holds the iterator across calls. It returns
`page A B rest A B` in numeric pair order, using `- -` for an empty part.
The cutoff is 0–144. Stage 30 compares interrupted and full lists on
three boards, including an exhausted iterator. Local intents can collide.

In a durable session the missing seat may send `resolve attempt tick A B`
with both complete tracks through that tick. The prefix and pending
partner order must match. Failure ends the session before a peer reply.
A turn error on stdout includes the field, operation, reason, uncertainty
bit, attempt and tick. Reopen before retrying. Stage 31 tests two decoding
failures, a conflicting partner, both sync errors and successful replay.

Season `race 11 52 00 2 128 512 ?? ??` takes duet arguments and prefixes
a winning path with its cost in turns. The board and complete first
frontier are shared. Workers explore alternating openings and write to
separate slots. Ties use numeric pair order. Stage 32 compares six paths
at widths 1 and 2 with Python breadth-first search, rejects an overlapping
write and samples the native child's Linux task directory during 60
bounded searches. A second task shows concurrency, without measuring speedup.

The durable peer command `confirm` reopens, replays and syncs the turn.
Only a nonempty history with both slots clear produces a confirmed Q
record. Stage 33 refuses pending and corrupted images. It also checks
E_SEAL when scoring tries to construct the sealed value directly from
a pending game. The seal restricts representation access to declared
members even with public fields. Replay and sync remain their responsibility.

[Spending](charge.vva) requires cost at most charge and ensures the exact
difference. Steps, props and transfers use it after acceptance. Stage 34
checks exact exhaustion and a refused fourth transfer. A direct cost of
six against five fails at the call with E_CONTRACT. Returning five after
spending one traps at the postcondition with R0010. A malformed order
remains an ordinary input error.

After a lost `resolve` reply, reconnect with `resume` and resend both
tracks. The latest completed tick after the rewind origin returns its
status only on an exact match, with no new pending action. A changed
prefix or either changed last order fails with conflict. Stage 35 drops
a successful retry's reply and checks five reconnects against the same
inode, exact journal bytes, receipt and charge.

### Rebuilding a league

Start a new season with `begin`. In the store place a stable copy of a
recovered season as `guest.campaign`, made with the same pack. Use
`rebuild slot attempt campaign` to replay a win into the next local slot
(1–32). Assign a stable campaign number (1–999999) to each independent
source before the first import. Preserve that number even when the source
appends more rows. The number is supplied by a cooperating publisher and
is unauthenticated. Never recycle it within a league.

The winning row includes a suffix `source campaign attempt`. A retry in
the original slot or any free slot returns `duplicate originalSlot` after
directory sync if level and both tracks match. Changed content for that
key or a slot occupied by another key gives `E rebuild 1 conflict`.
Only a new key may append. Stage 38 checks identical wins across campaigns,
multiple attempts in one campaign and invalid source suffixes.
Stage 36 recovers two final turns after different
sync errors, confirms both, creates their campaigns and checks league
ranks before and after duplicate imports with SQLite.

Run the complete recovery demonstration using local temporary stores and
Unix peers under `target/caverelay`. The driver supplies the entry grants
listed above, including a private writable directory for each session.
The pack and both tracks come from the checked fixtures and Python oracle.

```sh
for engine in interpreter native; do
  VALVALIA_CAVERELAY_TIMEOUT=600 nice -n 19 ionice -c 3 python3 -B examples/programs/caverelay/check.py "$engine" --stage 36
done
```

### Awarding a confirmed win

In a durable session `award 2` gives the season record for slot 2 followed
by Q on the same line. Forward only the five record fields to the season.
The sealed value binds both tracks and the score to one validated read.
Pending, empty and unfinished games cannot earn awards. Stage 37 fails
directory sync at publication and again at reopen, checks that the peer
receives no status or award, and reopens successfully to verify the win.

### Lost import reply

Run the focused check with `--stage 39` on both engines. It stops a private
season process at a Unix socket barrier after rename and before directory
sync. A new process reads the row, retries at another free slot and
checks the original slot and unchanged standings. A slot-only lookup
writes two rows in this test. The test also changes one track without
changing the score. On actual storage loss before directory sync either
complete image may survive. If the old one survives, use its next free
slot. After a sync error reopen and retry before relying on the reply.
The separate loss model in stage 20 covers disappearing names and bytes.

### Borrowed recordings

The [selection fixture](fixtures/pick.vva) expects canonical campaign
bytes from a successful recovery. Stage 40 gives it three winning rows
and queries four source keys in a different order. The index drops before
either track is read. The outer loop and inferred inner collect allow the
data to outlive the plan. The check separately tries a nested map, a named
collect argument and a premature drop of the data owner.

Stage 41 sends those same slices through a [sealed window](fixtures/window.vva)
and a concrete callable. It checks an empty selection, an empty track
and the full results. Explicit matching transfers the whole value.
The probes try an erased callable, conversion with Result::ok and
direct field access from another module.

Stage 42 [reuses a row buffer](fixtures/exit.vva) after a miss. It reads
a borrowed field and exits on the second and third rows, then checks
a missing key. Conditional exit and explicit scopes must agree. Clearing
the buffer before reading that field must fail.

### Moving scores

Stage 43 requires local Git object
`40cb3efbd5e0877609a0f0009494f28df9aebe4b` and tar. The [checker](frame_check.py)
extracts Row Query with LICENSE and NOTICE, verifies all three input files
against the pin and uses its unmodified frame.vva alongside ranked.vva.
The [entry](fixtures/frames.vva) reads at most 4096 bytes of trusted score
fixtures with input and out grants. It compares every score and energy
window of width three across two leagues, including ties and eviction.

Stage 44 keeps a [lazy iterator](fixtures/adapter.vva) across a page cut
and checks empty and partial pages. The last invalid slot must surface on
the second page through From and `?`. Changing only the required partition
key type must fail at the generic boundary.

### Shared mission replay

Stage 45 uses [a bounded entry](fixtures/work.vva) with input, out and
threads grants. It takes a trusted mission, a list of split offsets and
up to 32 known winning attempts (campaign, attempt and both tracks) in
32768 bytes. Both halves share one mission and the same immutable input.
The checker compares every assigned slot, score and rank at widths 1 and
2 against sequential Python replay. It tries both empty halves, two
uneven cuts and a deliberate overlap. On Linux a separate width-two run
samples the native child's task directory during 128 batches.

Stage 46 grows seed 422030 from three to thirty rows. Each triple contains
two separate campaigns tied on score and an exact retry. Each answer
contains all input assignments and the stable unique league. The checker
uses Linux wait4 on the interpreter running checked IR or on the native
executable. It records wall seconds for three launches after
one warmup, including process startup and I/O. IR preparation is outside
the timer. Native build is measured separately. Width is one.
A further checked run under GNU `/usr/bin/time -f %M` records peak KiB
without inheriting the Python driver’s memory at fork. A reading of zero
means the host did not report a measurable peak.

Stage 47 adds a clock grant to a private [timed loop](fixtures/phases.vva)
over the thirty rows. It measures decode, replay, slot lookup and ranking
in nanoseconds within one process. All four batches must print every
expected answer. The first warms up. The other three give the median.
Validation and printing follow the last clock read.

Stage 48 [clones four cells](fixtures/clone.vva) 1200 times per batch
with clock and out. Removing the vector constructor makes a fixed array.
Both versions must give the same sum and final cells in every batch.
The clock includes clone, update, accumulation and replacement.

Stage 49 repeats all four intervals at 10×, then adds one wait for
both robots at the start of every attempt. Compare the product with
a private four-cell array variant for both shapes. Only this test
specializes the overlay. Real caves have 2 to 100 cells.
