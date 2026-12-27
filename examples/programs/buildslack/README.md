# Build Slack

Compare the completion time and critical tasks of a supplied build graph
with unlimited workers. The program reads stdin and writes stdout. It never
runs a build.

Each line describes one task. Its zero-based line number is its ID. Write
the old and new durations (integers from 1 to 99), followed by the distinct
IDs of any prerequisites, all smaller than this ID. Separate fields with
ASCII whitespace. The limit is 12 tasks. An empty graph takes zero time.
Malformed graphs print `invalid graph`.

## A tie breaks

In [diamond.txt](diamond.txt), tasks 1 and 2 both need 0, and 3 needs both.

```text
1 1
4 2 0
4 4 0
1 1 1 2
```

Run from the repository root with `VALVALIA_COMPILER` set to the compiler path.

```sh
d=examples/programs/buildslack
"$VALVALIA_COMPILER" run "$d/main.vva" --engine interpreter --grant input --grant out < "$d/diamond.txt"
```

```text
old 6 new 6
entered []
left [1]
```

Both branches originally took four units. Speeding up task 1 gives it
two units of slack. Task 2 still holds up task 3, so completion stays at 6.
Try [sinks.txt](sinks.txt) for several exits and an isolated task.

## How it works

For each schedule, a forward pass computes the earliest finish of each task.
A backward pass computes the longest stretch of work **after** that task.
Their sum counts the task once and gives the longest path through it.
Equality with the maximum finish time places it on at least one critical path.

[The program](main.vva) suspends the same `report` function twice. It requests
each critical ID once, even at a fork or join shared by many longest paths.
Only the ID matters for equality. `std::turn::interfere` cancels matching
requests before output. Positive requests entered the critical set and
negative ones left. Each list is sorted by ID.

## Check both engines

```sh
export VALVALIA_COMPILER
python3 examples/programs/buildslack/check.py interpreter
python3 examples/programs/buildslack/check.py native
```

[The check](check.py) enumerates every source-to-sink path in each valid
case and unions the IDs on all paths tied for the maximum. It compares
both times and both differences, and checks invalid inputs separately.
