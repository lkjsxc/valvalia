# Cave Relay

Run a mission from the repository root with a built valvalia compiler.

```sh
export VALVALIA_COMPILER=target/valvalia
game=examples/programs/caverelay
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$game/main.vva" --engine interpreter --grant input --grant out --grant threads=1 < "$game/fixtures/demo.txt"
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B "$game/check.py" "$engine" --through 2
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
