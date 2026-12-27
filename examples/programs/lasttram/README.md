# Last Tram

Run the [midnight example](demo.txt) from the repository root with a built
valvalia compiler on your path. The program reads a UTF-8 timetable and its
commands from standard input and writes records to standard output.

```sh
export VALVALIA_COMPILER="$(command -v valvalia)"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/lasttram/main.vva \
    --engine native --grant input --grant out < examples/programs/lasttram/demo.txt
```

Owl reaches Loop at 1440. A two-minute transfer leaves one minute to
spare before Star departs at 1443. The first one-minute delay uses that
margin. After the second, the old connection misses by one minute and
the best ride is Moon all the way to Hill.

## Input

Each nonempty line is a record with whitespace between fields. Names are
single tokens, case sensitive and unique within each kind. Declare stops
before using them. All minutes are decimal integers from 0 through 2879,
including transfer minima and delays. The second midnight starts at 1440.
The program reads the input into memory before processing the records.

```text
stop NAME TRANSFER
trip NAME STOP ARRIVAL DEPARTURE [STOP ARRIVAL DEPARTURE ...]
query FROM TO READY
delay TRIP MINUTES
cancel TRIP
end
```

A timetable holds up to 24 stops and 24 trips with 1 to 12 calls apiece.
Arrival may equal departure. The next arrival must strictly exceed the
previous departure. Stops may repeat. The first command closes declarations.
Up to 32 commands follow, counting invalid attempts. The optional `end`
starts an independent timetable and clears the last query.

Delays add to earlier delays. A cancellation is permanent. Unknown trips,
updates to cancelled trips and delays taking even the final departure
past 2879 fail without changing the timetable or last answer. An invalid
declaration or command limit violation skips the rest of that timetable.
Other command errors allow the next command.

## Answers

The first boarding can depart at the ready minute. A change requires the
stop minimum, with equality allowed. Staying aboard costs no transfer.
Rank by arrival, then boarding count, then the sequence of triples
`(trip name, board index, alight index)` in lexicographic order. All
indices start at zero. A query from a stop to itself takes zero legs.

```text
route ARRIVAL BOARDINGS TRANSFERS TOTAL_WAIT
leg TRIP BOARD ALIGHT DEPARTURE ARRIVAL WAIT
```

One leg record follows per boarding. Wait includes time from readiness
to first departure and all time between legs, including transfer minutes.
Dwell aboard a trip counts as riding. Exhausting the departures without
a route gives `unreachable`. A rejected record gives `error CODE`. In
particular, `time` means an invalid minute and `order` means a dwell or
travel violation. The defensive `search` error indicates exhaustion of
the label budget. Valid schedules fit that budget.

A successful update before any query gives `updated`. Otherwise the
program checks the previous answer in order under the new times, prints
one of the following records, then answers the last query again.
The new result becomes the one checked on the next edit.

```text
old none
old valid ARRIVAL
old cancelled LEG_INDEX TRIP
old missed LEG_INDEX TRIP MISSING_MINUTES
```

## Search and checks

[Search](search.vva) sorts at most 24 × 11 adjacent-call edges by departure
time. Positive travel puts every predecessor earlier in that order. At a
fixed edge arrival, every rider can make the same onward choices, including
staying aboard. Extending the last leg changes its common alight index in
the same way for all those riders. One best prefix per edge therefore
suffices. The stop list retains *all* such arrivals for later transfers.
An earlier arrival on another trip cannot replace a through rider.
[Recovery](route.vva) walks predecessor indices. The resulting legs own IDs
and borrow names from the timetable only when needed. [Schedule views](schedule.vva)
supply either original times or cumulative changes.

Run the checks with the same compiler variable from the repository root.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/lasttram/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/lasttram/check.py native
```

[The oracle](check.py) enumerates feasible boardings and every later
alighting on small timetables, ranks complete paths and replays each
winning leg against the calls. It includes [ties and edits](ties.txt),
seeded schedules and a timetable reaching all 264 edges. A scratch
variant drops a through rider behind an earlier arrival at X in
[the through case](through.txt). It must change B's arrival at 8 to
`unreachable`.

A second scratch check adds a mutator to the [sealed minute](minute.vva).
Writing 2879 succeeds. Writing the constant 2880 produces `E_CONTRACT` at
the method boundary on the tested compiler. This [invariant](../../../docs/language.md#mutable-sealed-invariants)
checks a scalar bound. The input parser validates times before construction,
and the route checks establish feasibility separately.
