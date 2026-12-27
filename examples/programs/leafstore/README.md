# Leaf Store

Leaf Store orders byte strings lexicographically. Keys have up to 23 bytes
and values up to 24. Write each as pairs of lowercase hexadecimal digits,
or a single dash for zero bytes. Commands arrive on standard input, one per
line. A put replaces an existing value and prints nothing. A get prints the
value or `?` for absence. A scan includes its lower bound and excludes its
upper bound. Use `*` in the upper position for no upper bound. Each row has
a key and value separated by one space. A single dot ends the scan.

From the repository root, set VALVALIA_COMPILER to the valvalia executable.

```sh
printf 'put 00 61\nput 0000 -\nget 00\nscan - *\n' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine native --grant input --grant out
for engine in interpreter native; do
  python3 -B examples/programs/leafstore/check.py "$engine" --through 2
done
```

Expected command output

```text
61
00 61
0000 -
.
```

The in-memory tree lasts one invocation. Page zero is reserved. A branch
points to each child by its exact minimum key. Descent takes the greatest
minimum at or below the search key, defaulting to the first child. A split
divides ten slots equally and propagates the new right minimum up the path.
Leaves also link forward so scans need one descent. Input and output are
buffered in memory. The test uses a fixed random seed and computes the
entire response independently with a Python dictionary and sorted keys.

`delete KEY` silently removes a key if present. When a child drops below
five entries, it takes a spare from its neighbor or merges with it. A root
left with one child yields its place to that child. The test starts with
`audit` to check the structure after every subsequent command. This walks
the entire tree, checks occupancy, ordering, separators, equal leaf depth,
forward links and reachable pages, and stops on the first invariant failure.
The cumulative test adds a random drain, both directions of borrowing and
mixed writes and deletes to the original workload.
