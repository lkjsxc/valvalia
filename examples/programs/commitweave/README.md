# Commit Weave

A byte-oriented version store with its own wire format. Use an empty scratch
directory for each replay. Names are lowercase hexadecimal SHA-1 of complete
records. This is an exercise in identity and sharing on trusted fixtures.
SHA-1 is unsuitable for adversarial integrity checks.

## Records

Integers are unsigned big-endian. A record starts with a tag byte and a
four-byte payload length. No trailing bytes are allowed.

* `B` holds uninterpreted bytes.
* `T` holds a concatenation of entries. Each holds a one-byte child kind
  (`B` or `T`), a zero-terminated component and a 40-byte child name.
  Components are nonempty printable ASCII excluding space, slash, `.` and
  `..` as whole components. Sort by component with a trailing slash appended
  for directories.
* `C` holds a 40-byte tree name, eight-byte timestamp, one-byte parent count,
  that many 40-byte commit names and the remaining bytes as the message.

The input is a UTF-8 command per line. `splits TEXT` prints the digest for
every two-part split of TEXT. `record HEX` decodes and re-encodes a record,
printing its name and bytes or an error with a zero-based byte offset.

## Loose objects

The replay entry owns a Directory named `files`. Each object lives under its
first two hex digits with the remaining 38 as its filename. `put HEX` stores
a complete record, `read ID` opens and verifies it on disk, and `list` prints
the sorted names. Existing objects must be byte-identical. Use one writer
and a fresh directory. There is no recovery from a partial file write.
The `inspect` entry handles only `record` and `splits` without file authority.

## Work tree

`add PATH HEX` creates or replaces a file. `mkdir PATH` adds an empty
directory. Paths have at most 64 components. Parent directories are implicit.
`rm PATH` removes that file or subtree, including ancestors left empty.
`tree` writes a snapshot and prints its name. `walk ID` starts with a cold
cache and lists files and empty directories. In the fixture the driver
substitutes the last independently computed tree name for `@`.

The builder sorts full paths and groups adjacent paths with the same
directory prefix. It then orders child names with the slash rule before
encoding. The walk keeps outstanding subtree names on a stack and loads
one group of entries per advance. Consume a group before advancing again.
