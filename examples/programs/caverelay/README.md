# Cave Relay

Run a mission from the repository root with a built valvalia compiler.

```sh
export VALVALIA_COMPILER=target/valvalia
game=examples/programs/caverelay
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/main.vva" --engine interpreter --grant input --grant out --grant threads=1 < "$game/fixtures/demo.txt"
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B "$game/check.py" "$engine" --through 3
done
```

The game reads whitespace-separated UTF-8 records, one per line. Empty lines
are ignored. A line holds at most 1024 bytes before LF. Numbers use unsigned
decimal notation. Invalid input emits `E verb field reason` with a zero-based
field index counting the verb and leaves the session unchanged.

* `M width height limit posA chargeA posB chargeB tiles ore` starts a mission.
  Each side is 1–10, time 1–40, charge 0–12. Cells start at zero in row-major
  order. Each of the last two fields contains one digit per cell. Tile 0 is
  floor, 1 wall, 2 exit, 3 pad, 4 unstable, 5 and 7 plates, 6 and 8 their respective gates. Ore is 1 for a single loose load, 0 for none.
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
