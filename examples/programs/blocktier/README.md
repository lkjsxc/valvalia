# Block Tier

From the project root, set VALVALIA_COMPILER to the valvalia binary and put
rustc on PATH. Run these cumulative checks, increasing N for later stages.

```sh
N=1
nice -n 19 ionice -c 3 python3 -B examples/programs/blocktier/check.py interpreter --through "$N"
nice -n 19 ionice -c 3 python3 -B examples/programs/blocktier/check.py native --through "$N"
```

Use a **fresh empty scratch directory** as files. Images are overwritten.
Input is UTF-8, one section header then one command per line, blank lines
between sections. See fixtures/01 for 64-byte block reads and writes.
The write seed XOR byte index gives the data. IDs are zero based.

```sh
mkdir -p target/bt
"$VALVALIA_COMPILER" run examples/programs/blocktier/main.vva --engine native \
  --grant files=target/bt --grant input --grant out < examples/programs/blocktier/fixtures/01
```

## Replay

Use the command above with this input for an ordinary run. Each `store`
section formats a fresh main.img and cache.img under the files grant.
No mounting or privileged operations are involved.

```text
store
mkdir /box
create /box/a
write /box/a 62 abcde
sync
rename /box/a /gone
crash
read /box/a 60 7
```

The final read emits `00006162636465`. `write PATH OFFSET TOKEN` stores
UTF-8 bytes with no whitespace and overwrites from a zero-based byte
offset. Holes read as zero. `read PATH OFFSET COUNT` stops at EOF and
emits lowercase hex. Rename moves a file without replacing a destination.
`unlink PATH` removes a file or an empty directory. Paths start at root.
Empty components are skipped, dot stays put and dot-dot stops at root.
Path error offsets count nonempty parts starting at zero. Names occupy
1 to 14 bytes. A directory has four slots. The first error stops replay.

`sync` commits all pending changes, including an incremented epoch.
`crash` discards volatile state and rereads the main file. The final
tree includes pending changes, sorted by output row, directories with a
trailing slash, files with byte length and 32-bit FNV-1a in hex. Use
a final sync to leave a matching image on disk.

## Disk format

All blocks occupy 64 bytes. Multi-byte integers are little endian.
The main file has 147 blocks. Its first 49 are the home image.

| Blocks | Contents |
| --- | --- |
| 0 | BT, u16 epoch, two pairs of u32 allocation bits and u8 free count (inodes, data), zero fill, seal |
| 1–8 | Inodes 0–7, root 0. Kind 1 file or 2 directory, id, parent, extent count (one byte each), u16 length and generation, up to 18 triples of logical start, data index and run length, seal |
| 9–16 | One directory page per inode. Four 16-byte slots hold length (zero for empty), inode id and name padded with zeros |
| 17–48 | Data pages, indexed from zero. At most 32 allocated, maximum logical size 16384 bytes |
| 49–146 | One transaction of at most 49 records |

A seal is the u16 fold starting at 1 and replacing s by (257s + byte)
modulo 65521 over preceding bytes. A journal record contains 0x42,
record count, zero-based ordinal, target block, the target's last two
bytes then its first 62, zeros to byte 126 and the two-byte record seal plus one. This keeps an unwritten zero tail invalid.
Epoch and file generation stop at 65535.

Three cache slots in cache.img hold data. A clock hand skips pinned
frames and gives referenced slots a second chance. Hits fetch the file
bytes. Dirty victims go to the volatile working copy. Slot numbers
survive changes to the other frames. Pin both before borrowing a name
across a shared read. A mutable refill requires ending the name borrow.
Cache tags and pins are discarded on crash. Unlinked bytes can remain
in unallocated blocks. Reuse starts from zeros.

The simulator starts with a formatted disk. It writes all redo records,
syncs, installs home pages, syncs, erases the log from the front, and
syncs. Recovery accepts a complete batch or ignores the entire log.
A complete log can be replayed repeatedly. Cuts assume ordered writes
to the main file, one block at a time, with no external writers.
A crash before the last valid record gives the previous sync, a crash
from that record onward gives this sync. No guarantee about a real
host crash, unordered or malicious disk modifications, or concurrent
processes is implied. The in-memory replica and small images are for
testing correctness, with no claim of hardware acceleration.

## Fixtures

Sections 01 through 08 exercise blocks, two bitmaps, all single-bit
inode corruptions, extent runs, directory slots, path faults, journal
cuts and clock replacement respectively. These diagnostic modes take
the supplied fixture grammar. The Rust witness uses flat bytes, sets,
maps and slot arrays. Section 09 uses `verify` to start with Python's
start.img and compare every ordered main write cut against the entire
prior or next home image. Python independently builds the full disk,
cache and movement trace, and compares reads and every sync and crash
tree with the Rust map replay. Only trusted fixture directories should
be used. The checker builds its Rust witness in a private directory
under target and runs one valvalia engine per invocation.

## Inspecting an image

Supply an `audit` header followed by basenames, one per line, under the
same grants. This reads the 147-block image, replays a complete journal
into private memory, checks bitmaps and inode seals, scans every allocated
extent, and walks the directory graph from root. Reports use zero-based
data block and inode numbers. An invalid global header stops inspection
of that image. The checker does not repair or rewrite its input.

Section 10 compares six damaged images with Rust, plus clean and torn
controls. Repeat the torn test with a scratch build missing only the
journal checksum predicate using the commands below.

```sh
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B examples/programs/blocktier/check.py "$engine" --through 10 --mutant
done
```

The fixture cuts the record after 64 bytes. Its replacement inode points
to data block 0, already owned by inode 1. The normal checker reports
`ok`. The mutation must produce exactly `double 0 1 2` and `leak 1`.

## Cache measurement

Stage 11 runs a separate entry in the same source with a monotonic clock
and no directory access. It exercises the ordinary cache over 16 memory
blocks with three resident slots, without file I/O. For example,

```sh
echo 'trace 5000' | "$VALVALIA_COMPILER" run examples/programs/blocktier/main.vva \
  --entry benchmark --engine native --grant input --grant clock --grant out
```

The count is 1–5000 operations per phase. The four phases cycle through
three hot pages, sweep 16 pages with one write per four accesses, sweep
with three writes per four, and mix two hot pages with an occasional
cold page. Each time includes movement formatting and dirty flush.
Reporting, checksum comparison and compiler startup are outside the
interval. The Rust witness uses direct byte updates, models clock events
independently and checks cumulative observation and image digests,
trace byte counts and digests per phase, and every final byte.

## Ownership controls

Section 12 lists the expected valvalia and Rust diagnostics. Each pair
under fixtures/loans uses identical source for both languages. The harness
runs each passing twin on Rust and the selected engine with no grants.
The invalid partner must fail at the named ownership check. The five
cases cover eviction during a live borrow, overlapping mutable views,
a returned local name, a consumed handle and a journal iterator kept
past the image lifetime.
