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
  python3 -B examples/programs/leafstore/check.py "$engine" --through 3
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

## Page image

`image` writes the entire image on one line in hexadecimal. `reload` replaces
the tree with one decoded from those bytes in memory, checking its structure
before use. Both commands need enough memory for a complete copy.

Page numbers are zero-based, each 512 bytes. All multi-byte integers use
little-endian order. The first page begins with ASCII `LEAF0001`, then the
root number and total page count as two u32 values. A node stores a one-byte
tag (1 leaf, 2 interior), a one-byte entry count and a u32 next-leaf number
at offset 4. Zero ends the chain. Empty retired pages contain zeros.

Slots start at offset 16 with stride 49. Each stores a one-byte key length,
23 key bytes, a one-byte value length and 24 value bytes. Unused space is
zero. Interior values are four-byte child numbers. At most nine entries
persist, leaving a temporary tenth slot during splits. Borrowed leaf and
interior views read the same frame format without allocating keys.

The test constructs a complete four-page image independently, including
padding, a split at a prefix key, both child numbers, and a value shortened
to zero. It compares the bytes before and after reloading and checks all
lookups and a scan. The random workload reloads after insertion and again
after deletion and reinsertion.
