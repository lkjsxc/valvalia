# Upload Pace

An offline, integer-tick planner. Feed one UTF-8 workload per line to standard
input. Each response ends with a line containing a single dot. No files or
network grants are needed.

```text
inspect T N link_capacity link_rate (id capacity rate)... (tick start id name bytes)...
```

Supply exactly N client triples numbered 0 through N−1 in order. Use unsigned
decimal integers. T is 1–128, N is 1–16 and rates and capacities are 0–1,000,000.
Up to 64 events follow in nondecreasing tick order (0 through T−1).
Use unique names of 1–24 ASCII letters, digits or underscores. Each length is
positive. At most 65,536 bytes in total bound the worst case of one trace
record per byte. The line limit is 4,096 bytes. Input is buffered as a batch,
so the caller must fit that batch and its work space in available memory.

The reply gives `valid ticks clients events bytes` or `error kind word` at
the one-based word position. Position zero covers whole input or line errors.

Use `send` in place of `inspect` for a single client. At each tick, enqueue
arrivals, add one refill to both balances (initially zero), cap each and send
while both can pay. Each `send tick name offset count` is a maximal consecutive
run within a tick. Offsets start at zero.

From the repository root, with the compiler path exported, its library beside
it and Rust on PATH, run

```sh
p=examples/programs/uploadpace
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/bounds.txt"
python3 -B "$p/check.py" interpreter --through 2
python3 -B "$p/check.py" native --through 2
```
