# FAT16 inventory and recovery planner

`main.vva` reads one stable, regular `card.img` in a granted read-only
directory. Use only synthetic images. Inventory and comparison read
the boot sector, directory sectors and the addressable words in each
FAT. They skip padding and file contents. The program never extracts
data, follows an image name on the host or writes to an image. An
`ok` result concerns allocation only.

## On-disk subset

The volume starts at byte zero with the 55 AA signature at bytes 510–511.
The maximum image and volume size is 8 MiB. Sectors are 512 bytes, clusters
one or two sectors. Exactly one of the 16-bit and 32-bit sector counts is
nonzero. Require reserved sectors, one or two FATs of equal declared width
and a fixed, nonempty root. Round the root up to whole sectors but read
only the declared slots. The data area must have at least 4,085 full
clusters and the FAT must hold those entries plus two reserved words.
The image limit keeps the cluster count below the FAT32 threshold.
Ignore trailing bytes within the limit. All multibyte fields are little
endian. The filesystem label and the contents of the boot code play no role.

Walk physical slots in depth-first order, recording each directory before
its children. Skip deleted entries, volume labels and the two dot entries.
Long-name slots can annotate the next short entry. A zero first byte
ends the directory, even if its chain continues. Use the stored ASCII
8.3 alias with right space padding removed.
Reject empty stems, internal spaces, non-graphic bytes and FAT
punctuation forbidden in short names. Ignore case flags. Trace each
directory's allocation independently. Expand the distinct prefix of a
broken chain, stopping on a previously scanned directory cluster.
An alias therefore claims its own clusters without duplicating children.

## Records and limits

The report is UTF-8 with tab-separated fields and LF endings. It starts
with one record per entry. The six fields are the
one-based record ID, kind (`F` or `D`), path, unsigned logical size in
bytes, runs and status. Runs are comma-separated `firstCluster+count`
pairs in chain order or `-`. Include surplus allocation and each unique
in-range cluster through the first damaged link. Cluster 2 starts at the
first data sector.

- An empty file with start zero is `ok`. Other starts must be in the
  data range. A repeated cluster gives `loop`, an out-of-range cluster
  `invalid`. Disagreeing copies give `mirror` before either link is used.
- Link 0 gives `free`, 1 and FFF0–FFF6 give `reserved`, FFF7 gives
  `bad`, and FFF8–FFFF end a chain. Only a normal end triggers the
  length check. Files require exactly the rounded-up cluster count
  (`short`, `long` or `ok`). Directories require size zero (`dir-size`
  or `ok`).
- All distinct records sharing any claimed cluster get `+shared=`
  followed by the sorted, comma-separated IDs of the other owners.
  This includes earlier records, directories and damaged chains. IDs
  remain unambiguous even if names repeat. Only plain `ok` means intact.

The inventory follows the entries. A `map` record gives the region,
absolute byte offset and byte length. Intervals are half-open. Read
`reserved`, `fat0`, optional `fat1`, `root`, `data` and `slack` in
that order. The root includes sector padding. Data covers only whole
clusters. Slack covers the remaining declared sectors, even when its
length is zero. Extra image bytes fall outside the map.

For each zero-based copy, `fat` gives the copy number and counts of
free words, valid links, ends, bad, reserved and invalid words, in
that order. Omit the two header words from the counts. For each
unequal pair, in ascending cluster order, `diff` gives the word index,
then the absolute byte offset, unsigned value and class of each copy.
The last two fields are the uncertain cluster's data offset and byte
length. Unequal header words use `-` and zero. Compare the raw values
even when both mean end. The traversal still claims the cluster with
the disputed word, marks its chain `mirror` and follows neither copy.

A `slot` record for each entry gives its ID, short slot byte offset,
parent's short slot offset (zero for the fixed root), starting cluster,
physical offset of the first long-name slot and UTF-8 name. The last
two fields are `-` and `-` when there is no accepted run. The offset
distinguishes a valid name of `-`. Keep paths in short aliases. Do not
normalize Unicode or interpret the long name as a host path.

A run starts at a LAST slot, counts down from 1–20 through ordinal 1
and ends immediately before the short slot in the same directory.
Require attribute 15, zero type and cluster, and the rotating checksum
of all 11 alias bytes throughout. Decode 1–255 UTF-16 units in logical
order. A partial last chunk needs NUL followed by FFFF padding. Reject
stray padding, broken pairs, characters below U+0020 and
`" * / : < > ? \ |` (spaces in this list separate characters).
Damage discards the annotation and preserves the alias.

Each `own` row gives the first cluster, count and ascending comma-separated
short slot offsets claiming that entire interval. Coalesce adjacent
clusters with identical claimant sets. For each consensus link traversed
by multiple owners, `edge` gives source cluster, target and claimant
offsets. The `loop` rows use the same columns for owners closing a
cycle, including single owners. Order each group by source cluster.
A closing link is traversed once but adds no second claim to its target.

The `space` fields count claimed, orphaned, free, bad, reserved and
uncertain data clusters, then the number of claimed clusters with
multiple owners. Sum only the first six fields for the partition.
A claim takes precedence over any damage. Next set aside disagreements,
free, bad and reserved words. Other unclaimed clusters are orphaned,
including invalid outgoing links. Separate `bad` and `reserved` rows
list their unclaimed runs or `-`. A `join` gives the target cluster
and incoming orphan count when more than one orphan points to it.

An `orphan` row gives cluster runs, termination and raw terminal word.
Visit zero-indegree heads first, then remaining cycles, in ascending
order within each pass. Stop at `end`, `invalid`, `claimed`, `free`,
`bad`, `reserved`, `uncertain`, a `join` to a prior path or a `cycle`
in this path. Each orphan appears exactly once.

A file's `plan` row gives the short slot byte offset, logical size,
readable prefix length and comma-separated `byteOffset+byteCount`
ranges, or `-`. Merge contiguous bytes in logical order and clip to
the file size. Stop before shared clusters, disagreements and clusters
whose own word is free, bad, reserved or invalid. For a loop, stop
before the first occurrence of the repeated target. An early normal
end retains the available prefix. Surplus data is never planned.
The ranges express allocation evidence only. No payload is extracted.

The final `work` record counts successful logical metadata reads
and their requested bytes. Count one boot sector, one request per FAT
through the last addressable word, then one per examined directory
sector. Short-read retries within a request are included in its byte
count only once. The Rust snapshot reader predicts these counts from
the distinct sectors containing inspected slots.

Per-record damage leaves exit status zero. Fatal failures emit no rows,
one code plus LF on stderr and exit 2. The codes are `io`, `truncated`
(short boot or declared volume), `unsupported` (geometry or signature),
`oversize`, `name` and the following traversal limits. Root depth is
zero. Allow 16 directory levels (`depth-limit`), 128 records
(`entry-limit`), 4,096 examined slots including skipped and terminating
slots (`slot-limit`), and 8,192 total cluster claims counting shared
clusters once per owner (`claim-limit`).

## Snapshot comparison

With argument `compare`, read `card.img` and `after.img` in the same
read-only directory. Emit only `delta` rows ordered by short slot
offset. Fields after the tag are that offset, change kind, old evidence
and new evidence. Use `-` for absence. Evidence uses a vertical bar
between kind, local alias, long name or empty text, size, start cluster,
runs, base status, sharing flag, parent offset, data offset and cluster
byte size. The name checks exclude the separator. A parent's rename
therefore leaves unchanged child slots alone.

`add` and `remove` describe observed slots. Classify a single label,
size or allocation change on clean, unshared nonempty chains as
`rename`, `size` or `move`. A kind change or changed labels and
allocation together indicate `reuse`. Keep damage, sharing, different
parents or geometry, insufficient allocation evidence and remaining
combined edits `uncertain`. The evidence cannot establish historical
identity or reveal overwritten payloads. Identical evidence is silent.

## Bounded selection

With argument `query`, read `query.bin` beside `card.img`. The request
starts with bytes `46 51 31 00` and contains 1–512 little-endian records
of 36 bytes each. Seven unsigned 32-bit fields precede a 64-bit token.

1. Parent short slot byte offset, zero for root or FFFFFFFF for all.
2. State 0–7 for all, intact, non-ok base status, shared, mirror, loop,
   bad or short. Shared entries can also have a non-ok base status.
3. Inclusive lower byte offset.
4. Exclusive upper byte offset. Require a nonempty interval within the
   declared volume. Match any overlap with the short slot or a claimed
   cluster, including surplus allocation.
5. Page length from 1 through 128.
6. Start index within the filtered traversal, initially zero.
7. Zero for one page or one for all remaining pages.

Use zero for the initial token. Each `page` gives zero-based request
number, start, next index, next token and a comma-separated list of
short slot offsets in traversal order or `-`. Zero next index and token
mean completion. Resume with both returned values on the same image,
filter and page length. Only this mode reads the full image. Use
64-bit FNV-1a over all image bytes, the first 20 request bytes and the
little-endian next index, mapping zero to one. This catches accidental
staleness and provides no authentication or collision guarantee.
Malformed requests fail with `query`, bad intervals with `interval`,
stale cursors with `continuation` and unknown arguments with `usage`.
Failure suppresses earlier pages in the batch.

## Differential check

Run each command from the repository root. Use a private empty
`target/fatwalk` and Python 3.11 or later. Set `VALVALIA_COMPILER` to a
verified compiler with its corresponding adjacent `library`. Have
`rustc` on PATH or set `RUSTC` to its absolute path. Run one build
per command. The driver records compiler arguments, source digests,
library content, compiler digest and output identity, then checks them
before executing any case.

```sh
P=examples/programs/fatwalk
python3 -B "$P/build.py" check
python3 -B "$P/build.py" rust
python3 -B "$P/build.py" ir
python3 -B "$P/build.py" native
python3 -B "$P/compare.py"
```

`batch.jsonl` version 1 freezes 28 controls and seeds 630100–630211.
Each row gives the case ID, input length, SHA-256, raw boot fields in
header order and expected fatal code. Missing images have null length
and hash. Missing or incomplete boot sectors have null fields. Keep
invalid values as written. `batch.py` can generate this description
when absent. Replay verifies the descriptor before each case and asks
the Rust reader to decode each complete boot record independently.

Each run uses the same synthetic bytes for a separate Rust snapshot
reader, the native executable and the interpreter on exported IR.
Compare complete ordered stdout, stderr and status byte for byte.
After every process, check the directory listing, metadata and input
bytes. Only the driver creates or removes its own generated files.
The private transcript records case names, hashes, status and timings.
Every 16 cases the driver reports progress. Each interpreter process
handles one case. Execution medians rotate route order on the first
21 seeds, include process startup and exclude compilation, fixture
generation and post-run verification.

The hand-transcribed volume in `images.py` contains a file using
clusters 2, 3 and 9. A later file using 5 and 9 changes the earlier
verdict. Changing its expected peer ID must fail comparison. The
original cases expect 2,077 rows and 19 fatal outcomes. Controls cover
independent conflict groups, damage, aliases and both sides of each
traversal bound.

The default command exercises all 541 cases. The process timeout
defaults to 240 seconds to allow dense chains and bulk queries in
the interpreter. Set `VALVALIA_FATWALK_TIMEOUT` to a positive
number of seconds to adjust it.
Use `compare.py 2` for a focused check with nine regression controls,
including three timed seeds, and two hand-mapped geometries. Check
coverage on every accepted inventory. Probe one byte before, at and
after every distinct cut, including both ends, on the hand maps.
A mutation shifts data by a sector and must be rejected.

`compare.py 3` checks an equal pair, a padding-only edit and 64
single-word changes across both copies (seeds 640300–640363).
Recount all word classes and offsets directly from each image.
Dropping a discrepancy must fail.

`compare.py 4` checks 48 runs in the fixed root and a fragmented
directory. They include a split surrogate pair, 255- and 256-unit
names, deleted slots, broken checksums and bad ordinals. Each run is
followed by a second copy of the same alias without a run. A changed
alias must fail the raw-slot check.

`compare.py 5` compares both physical owners of cluster 9 and a
three-way overlap with repeated directory heads, separate conflict
groups and multiple loops. Reconstruct complete walks and closing edges
independently. Shortening the shared span by one cluster must fail.

`compare.py 6` packs all 6⁴ successor assignments over four vertices
plus free and end into disjoint regions. Check the partition against
the raw FAT, every path edge, joins and each termination. A changed
partition total must fail.

`compare.py 7` checks 38 files at both cluster widths, including
zero, exact and adjacent sizes. After every successful inventory,
the Rust witness takes the published `plan` rows on standard input,
reads each range from the same generated image and compares offsets
and reconstructed bytes to its own cluster walk. It must reject a
one-sector shift. The witness reads at most 1 MiB of plan text plus
one overflow byte, enough for 8,192 claims and 128 file headers.

`compare.py 8` checks 60 generated one-slot edit pairs (640800–640859)
and a multi-slot control, each against itself, forward and reversed.
Check evidence directly from raw bytes. A second forward addition
substituted for its reverse must fail.

`compare.py 9` compares 100 linear selections (eight directed filters
and seeds 640908–640999) to full listings and pages of 1, 7 and 31.
It resumes an explicit cursor and checks nine refusals including a
changed image byte outside the indexed metadata. A changed page start
must fail.

`compare.py 10` checks 128 mixed cards (641000–641127) and two
8 MiB cards, one with partial final allocation and one with a
16,317-cluster orphan. The default full replay includes these cases.
Use GNU `/usr/bin/time` for peak process RSS in KiB on those two
controls. Private timing files and the transcript stay outside the
input directory. Timing excludes the Rust prefix witness. The process
measurement includes engine startup and resident code.
