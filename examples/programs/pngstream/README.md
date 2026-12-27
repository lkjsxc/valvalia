# PNG Stream

This example reads one bounded byte stream from stdin. Commands write
the requested bytes to stdout. Export publishes a file and cleanup removes
a private staging name.
Input errors write the operation and a decimal position to stderr and
exit with status 1. The program validates the entire input before publishing
output. See the staging and export sections for publication failures.

From the repository root with a [built compiler](../../../README.md#bootstrap-and-use)
and Python 3 with Pillow, run the following in Bash.

```sh
export VALVALIA_COMPILER=target/valvalia
p=examples/programs/pngstream
nice -n 19 ionice -c 3 "$p/demo.sh"
mkdir -p target
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" ir "$p/main.vva" -o target/pngstream.vvair
pngstream() {
    nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run target/pngstream.vvair \
        --engine native --grant args --grant input --grant out --grant errors \
        --grant status --grant threads=1 -- "$@"
}
printf '\012\024\036\013\026\041' > target/pair.rgb
pngstream encode rgb 2 1 < target/pair.rgb > target/pair.png
pngstream inspect 1 < target/pair.png
pngstream decode < target/pair.png > target/decoded.rgb
cmp target/pair.rgb target/decoded.rgb
```

## Formats

- `encode MODE WIDTH HEIGHT` (rgb, rgba, rgb16 or rgba16) reads exactly
  width × height packed pixels, top to bottom, in the specified channel order.
  It emits filter zero and stored DEFLATE blocks of at most 65,535 bytes.
- `decode [FRAGMENT]` emits packed RGB or straight RGBA. No row padding,
  premultiplication or header is added. Indexed input becomes straight
  RGBA with the RGB triple copied intact at every alpha value.
- `inspect [FRAGMENT]` runs the same validation and emits ASCII records.
  `image` gives width, height and PNG color type. Each `chunk` gives its length
  field's file offset, type and payload length. `sizes` gives total IDAT bytes,
  inflated bytes and packed source bytes. Each `row` gives the zero-based row
  index, filter-byte offset in the inflated stream, packed offset and filter
  number. For Adam7, `pass` precedes the rows of each nonempty pass
  with its one-based number, width, height and filtered offset. Row and
  packed offsets count across passes, including row padding. `filters`
  counts rows using filters 0 through 4 in that order.
- `repack [SPLIT]` emits a canonical RGB or RGBA PNG. Indexed samples
  become RGBA. SPLIT (1..262144, default 32768) limits each IDAT payload.
  All IDATs belong to one zlib stream. A split that would exceed the
  256 KiB file limit produces `output.limit` with the projected file size.
- Optional FRAGMENT (1..262144) splits the input into borrowed slices that
  the reader must traverse separately, including across lengths and CRCs.
  Omit it for a contiguous borrow. Both modes buffer the bounded input.

The buffered commands accept up to 256 KiB. Each dimension is 1..128.
Both ordinary and Adam7 images are accepted. All five PNG color types
accept depth 8. Depth 16 excludes indexed images.
Depths 1, 2 and 4 require grayscale or indexed color. The compression and
filter methods must be zero. Ordinary rows use up to 131,200 filtered
bytes. Adam7 adds at most 7 × 128 filter bytes to 131,072 sample bytes.
Empty passes have no filter bytes. The zlib window must be 32 KiB with
no preset dictionary.
Stored, fixed and dynamic DEFLATE blocks are accepted. Text chunks (tEXt,
iTXt, zTXt) are CRC-checked and discarded by ordinary image commands.
For grayscale (type 0) below depth 8, values scale to 0..255. Each
packed row begins with its most significant sample. Filters apply to bytes
including the final padding bits, which are discarded after reconstruction.
Indexed PLTE size cannot exceed 2^depth.
Color types 2 (RGB) and 6 (RGBA) may carry a suggested PLTE. Type 3
(indexed) requires PLTE with 1..256 entries. It may have one tRNS with
1..entry-count bytes, after PLTE and before the first IDAT. Remaining
entries are opaque. Buffered commands also accept a checked pHYs
chunk. Other ancillary types, including color transformations, are refused.
Inspection reports source offsets and sizes before expansion.

The [indexed fixture](fixtures/indices.png) includes a one-byte IDAT, an
empty IDAT and a split Adler-32. Compare the complete result to the
[36 expected bytes](fixtures/samples.rgba).

```sh
pngstream decode 1 < "$p/fixtures/indices.png" > target/indices.rgba
cmp target/indices.rgba "$p/fixtures/samples.rgba"
```

## Live input

[stream.vva](stream.vva) accepts ordinary and Adam7 grayscale,
grayscale-alpha, indexed, RGB and RGBA images. The default output
is the whole image. Pass a maximum read size (1..4096, default 4096) or
`crop X Y WIDTH HEIGHT [READ]` to output just
a rectangle as raw bytes. Unkeyed grayscale stays single-channel, scaled to 8 bits
for depths 1/2/4. Channels at depth 16 retain network byte order. Input
limits are 270,336 bytes, width 1..256, height 1..128. No thread grant.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stream.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    -- 1 < target/pair.png > target/live.rgb
cmp target/pair.rgb target/live.rgb
```

A [cursor](wire.vva) checks CRCs across reads, joining consecutive IDAT
payloads on demand. The [inflater](inflate.vva) decodes stored, fixed
and dynamic blocks into a 32 KiB ring. The [row writer](window.vva)
uses at most 2,049 filtered bytes, two 2,048-byte predictor rows and 262,144
private pixel bytes for the requested rectangle only. It publishes after
Adler, chunk order, IEND CRC and EOF all pass. Errors reached earlier in
the live stream may precede a later chunk error.

The demo takes the rightmost nine columns from the last eight rows of
[a 129 × 9 Adam7 image](fixtures/wide.png). Its two-bit samples at (x,y)
are (3x + 7y + floor(x/8)) mod 4. The [72 expected bytes](fixtures/right.gray)
are these levels multiplied by 85.

## Buffered sample precision

Raw output uses one byte per channel at depths through 8. Depth 16 uses
two bytes per channel, most significant byte first. The output has three
channels (RGB) for grayscale or truecolor without a key, four (RGBA) otherwise.
Grayscale with alpha (type 4) repeats the gray channel three times and
copies the alpha channel. For types 0 and 2, tRNS contains one or three
big-endian 16-bit values within the source depth. The exact unscaled
sample tuple must match the key for alpha zero. Alpha otherwise takes
the maximum channel value. An explicit alpha channel excludes tRNS.
Repacking preserves every expanded byte even at alpha zero. Use the
IHDR depth and color type and the presence of tRNS to interpret raw output.

## Determinism

[The workers](candidates.vva) write five sets of residuals per row at
constant strides 3, 4, 6 and 8. They read original samples on both sides of the
join. Each returns borrowed candidates from its own part of a buffer of
at most 655,360 bytes. [The scoring rule](costs.vva) captures a table of
256 weights in an owned closure. It runs after the join and sums absolute
signed byte values widened before taking the magnitude. The lowest filter
number wins ties. The resulting rows go through the same stored-block
encoder as `encode`. This policy gives reproducible bytes without trying to
minimize the compressed file length.
Stage 16 adds `squared`. It ranks the same predictors by sum of squared
signed residuals, with the same tie rule, stored blocks and 32,768-byte split.

[The chunk writer](encode.vva) places big-endian lengths with
`std::antivalue` and settles each on the issuing draft immediately after
its payload. A return before settlement is a compile-time
error. Byte comparisons separately check the arithmetic and chunk order.

```sh
pngstream repack 13 < "$p/fixtures/indices.png" > target/canonical.png
pngstream repack 13 < target/canonical.png > target/again.png
cmp target/canonical.png target/again.png
```

## Fixed compression

`compress` uses the repack filters and one final fixed-Huffman DEFLATE
block if that zlib stream is strictly smaller than the stored version.
Otherwise it emits stored blocks. Both split IDAT at 32,768 bytes.
The [matcher](fixed.vva) searches up to 16 recent candidates per triple,
preferring the nearest equal-length match. It uses 4,096 bucket heads
and up to 32,768 links. Overlapping copies have lengths 3..258 and
distances 1..32768. A literal costs at most nine bits, and any match costs
at most 31 bits. Filtered input is bounded to 131,200 bytes.

`tokens` reports six decimal integers for that same search, in order of
literal count, match count, longest match, greatest distance, fixed zlib
bytes and stored zlib bytes. Counts describe the fixed candidate even
on fallback. The independent checks rebuild codes and inflate each chosen
stream with Python zlib.

```sh
pngstream tokens < target/canonical.png
pngstream compress < target/canonical.png > target/small.png
pngstream decode < target/small.png > target/small.rgba
cmp target/small.rgba "$p/fixtures/samples.rgba"
```

Stage 17 adds `bands CUT`, equivalent to `compress` with an explicit split
at row 0..height. The second arm reads one extra preceding row when present.
Cut zero at width one runs a single nonempty band. Only the join scores rows
and compresses the ordered stream.

## Build Mill archive

`archive` consumes 1..64 PNG members in Build Mill order. Each member
starts with a little-endian u16 payload length (1..2048), followed by a
complete PNG. The whole archive must fit in 16 KiB. The [decoder](archive.vva)
writes a little-endian u32 length before each decoded record. This length
covers width and height (little-endian u16 each), PNG color type (2 or 6),
depth (8 or 16) and expanded pixels in the same order as `decode`. The
private response is limited to 512 KiB. A member PNG error uses the
member's own offsets. Framing errors use archive offsets.

The [cold archive](fixtures/bundle.bin) contains the expanded indexed
fixture, a four-level row and a 16-bit transparent sample. Compare the
complete [decoded records](fixtures/records.bin).

```sh
pngstream archive < "$p/fixtures/bundle.bin" > target/records.bin
cmp target/records.bin "$p/fixtures/records.bin"
```

Stage 10 requires Git and tar with commit
`760d8633fa37e709013dcda71631b80b958cdd6f` in the object database.
The check exports Build Mill, LICENSE and NOTICE with `git archive`
under a temporary target directory. It runs the unmodified direct
`main.vva` on the selected engine with `--grant src=PATH --grant work=PATH
--grant input --grant out` and the recipe
`png bundle archive - z.png a.png last.png`. It verifies both generations
after changing only the last input.

Stage 22 adds `bundle INDEX...` on the buffered entry. Select 1..64 distinct
zero-based member positions. It validates even unselected PNGs, compresses
selected images as expanded RGB or RGBA and copies all remaining members
byte for byte, in original order. Input and output have the same Build Mill
bounds. The new bundle reaches stdout only after the final member passes.

## Exact palette

`indexed [LIMIT]` maps expanded 8-bit pixels to the first occurrence of each
RGBA tuple. RGB gets opaque alpha. Hidden colors and alpha differences
remain distinct. The [writer](indexed.vva) emits the smallest legal
1/2/4/8-bit depth, zero padding and filter zero. It omits trailing opaque
alpha bytes and chooses fixed or stored compression. A 257th distinct
color reports its zero-based pixel index. Depth 16 is refused to avoid
silently changing precision.
Stage 15 permits a smaller palette limit (1..256, default 256). The first
new color beyond it fails at its pixel position, without quantization.

Stage 18 adds `adam7` for the same exact palette subset. Each nonempty
pass starts fresh, uses filter zero and zero padding per row. All passes
share a single compressed stream.

## Cropping

`crop X Y WIDTH HEIGHT` uses a zero-based top-left origin and positive
extents. It validates all rows before selecting the rectangle. Each
[cropped row](crop.vva) borrows the decoded store. The two groups copy
their slices to disjoint destinations, then use the same filter selection
and compression as `compress`. Output precision matches `decode`.

```sh
pngstream indexed < target/canonical.png > target/indexed.png
pngstream crop 1 0 2 2 < target/indexed.png > target/crop.png
pngstream inspect < target/crop.png
```

## Failure positions

All positions start at zero. Container errors give file offsets, usually
the start of the offending field or chunk. Zlib and DEFLATE positions count
bytes in the joined IDAT payload, with decoder failures giving the consumed
prefix length. Row errors refer to the filtered stream. A bad palette index
names the pixel in row-major order after pass reconstruction. Crop errors
name the invalid origin or extent on the indicated axis. Size and dimension
errors give the observed value or the first excess byte. Argument errors
give the argument index or argument count. No partial pixel buffer or
listing escapes on a parse error.

## Verification

From the root, set `VALVALIA_COMPILER` as above. The harness needs Python
3, Pillow and Linux. Run sequentially. It caches emitted valvalia IR in
`target/pngstream` by compiler, entry path, source contents and grants. Each entry uses its
documented grants. Repeated small repacks also use `threads=2`. This
permits concurrency. The repack checks compare results across widths.
The filter checks also sample native tasks in a width-two child.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/pngstream/check.py interpreter --through 53 --controls
nice -n 19 ionice -c 3 python3 -B examples/programs/pngstream/check.py native --through 53 --controls
```

`--through` selects cumulative stages. Stages 1–4 cover encoding,
reading, palettes with failures and deterministic repacking. Stages 5–8
add packed rows, sample precision, Adam7 and live input. Stages 9–12 add
compression, Build Mill, exact palettes and cropping.
Stage 13 adds live crops, a byte-rounded origin mutant and a generic draft writer.
Stage 14 checks [typed row sinks](sink.vva) across all filters.
Live gray-alpha keeps both channels. Stages 15–18 exercise palette limits,
squared costs, band joins and interlaced output. Stages 19–23 check metadata,
staging, no-replace export, mixed bundles and bounded compressed text.
Stage 24 checks the same region across different IDAT splits and read sizes.
Stage 25 checks a staged crop, its export and failures outside the crop.
Stage 26 checks [case IDs](cases.txt) and detects an omitted refusal.
Use `--stage N` in place of `--through N` for one stage with its controls
and three old cases (RGBA 1×1, RGB 7×3 and short input).
The native harness builds once per source and thread width in each run.
Stage 12 requires a 64-bit target for the maximum unsigned crop extent.
`--controls` checks that reversing depth-2 samples reverses 0x1b levels
while 0x55 is unchanged. Filling another draft must produce `E_BRAND`,
then a helper fills the correct draft. The wrong RGB Sub stride must
reconstruct 10,30,60,61,63,66 where the valid decoder gives
10,20,30,11,22,33. Skipping a length on early
return must produce `E_OBLIGATION`. The checks use numeric fixtures,
independent Python chunk and filter calculations, zlib and Pillow.

## Provenance

[puff.vva](puff.vva) and its [license](LICENSE) come unchanged from
`b106cebad2ccf475daae42dba259a14234b24eed:examples/puff/`. That module
translates Mark Adler's puff.c from zlib 1.4 and retains its copyright notice.
The wrapper passes the exact filtered size as the output limit and checks
the returned code, consumed bytes, produced bytes and Adler-32.

[Pass reconstruction](scanlines.vva) returns two disjoint bands after
dropping its row reader. The generic sink scatters both before reusing
scratch. A scratch edit writes early and must fail the borrow check.

## Metadata

Stage 19 adds `metadata` on the buffered entry. After complete image validation
it emits records in file order. Each has the four type bytes, a big-endian
u16 payload length and the exact payload. One pHYs before IDAT holds two
big-endian u32 densities and unit 0 (unspecified) or 1 (metres). tEXt can
precede or follow IDAT. At most 16 distinct, case-sensitive keywords use
1..79 printable Latin-1 bytes without leading, trailing or repeated spaces.
A NUL separates each keyword from up to 1,024 non-NUL Latin-1 bytes.
Repeated keywords and iTXt fail this command. Stage 23 accepts zTXt
method zero with at most 2,048 zlib bytes and a separate 1,024-byte
inflation limit. It emits the equivalent tEXt record. Compressed errors
use offsets within the zlib stream. The live entry
still refuses pHYs. Repacking drops metadata.

## Private staging

Stage 20 uses [stage.vva](stage.vva) and the live input subset. Supply
the live grants and a private, stable, single-writer directory. The three
decimal ceilings count retained rows (output height plus three work rows),
encoded bytes and logical temporary file bytes. They exclude allocator
overhead, encoded work buffers and filesystem block rounding. The default output
uses ordinary rows, filter zero, stored blocks and at most 270,336 bytes.
Packed gray expands to gray8 or gray-alpha8 with a tRNS key. Indexed
samples expand to RGBA8. Other channels retain their input depth.

~~~sh
work=$(mktemp -d "$PWD/target/png-stage.XXXXXXXX")
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stage.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    --grant root="$work" -- 131 270336 270336 < target/pair.png > target/staged.png
cmp target/pair.png target/staged.png
rmdir "$work"
~~~

The [spool](spool.vva) exclusively creates stream.part, rejects short
writes, syncs, verifies every byte, unlinks and streams the held descriptor.
A failed cleanup or interruption may leave the private name. Remove it only
with all writers stopped. Publication read failures name the bytes already
sent. A stdout write failure traps with R0007 and can leave a prefix.

Stage 25 allows `crop X Y WIDTH HEIGHT` after the three budgets for
both streaming and export. The crop bounds apply to the live source.
The program keeps the cropped pixels and checks the entire source,
including rows below the rectangle, before creating a private file.
For instance, `export a 5 76 76 crop 117 7 3 2` takes a 3 × 2 gray8
rectangle from [wide.png](fixtures/wide.png) at exact budgets.

## No-replace export

Stage 21 uses the same entry and grants with arguments
`export a 131 270336 270336` or slot `b`. A writer must own its slot
(a.part or b.part). Readers open only image.png. Writers need a trusted
directory with no other modifiers and a filesystem supporting file sync,
atomic no-replace rename and directory sync. On success stdout is empty.
An occupied name returns export.rename 17. A directory sync error reports
export.uncertain with the complete visible length. Never delete a winner
on an error. Reopen it before deciding whether to retry. Interrupted slots
can be discarded after stopping their writers, or use the other slot.

~~~sh
work=$(mktemp -d "$PWD/target/png-export.XXXXXXXX")
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stage.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    --grant root="$work" -- export a 5 76 76 crop 117 7 3 2 < "$p/fixtures/wide.png"
pngstream inspect < "$work/image.png"
rm "$work/image.png"
rmdir "$work"
~~~

The test gates both processes with a file lock, kills scratch writers
before and after rename, and restarts with unchanged code. Separate
modeled restarts drop unsynced data or directory changes. An unsynced
rename may be absent or present. The model assumes a synced file and
a completed atomic rename whenever the new name survives. It makes
no physical power-loss claim.

## Live region modes

Stage 27 accepts indexed live input at 1, 2, 4 or 8 bits. PLTE and optional
tRNS occupy at most 256 RGBA entries. Live and staged crops expand to RGBA8,
including RGB beneath zero alpha. A missing entry anywhere in the source
reports palette.index with the zero-based raster position, even in Adam7.

Stage 28 optionally takes a second X Y WIDTH HEIGHT after the first
crop. The rectangles must be disjoint, with equal widths and combined
height at most 128. One pass fills a single PNG, first selection above
second. The row ceiling covers both heights plus three. For example,
export a 6 77 77 crop 3 1 2 2 0 0 2 1 publishes a 2 × 3 gray8
image from wide.png. Overlap reports crop.overlap, unequal widths
crop.width. A bad discarded row or trailer prevents publication.

Stage 29 maps packed samples from a borrowed pass row straight into
the indexed sink. A changed writer that settles on a different draft
must fail with E_BRAND.

Stage 30 reserves complete chunks including framing after the signature.
The same [budget](budget.vva) counts bytes of completed Build Mill recipes.
Run check.py ENGINE --stage 30 --controls with the pinned Build Mill
commit dc77774c968d35aba175f7cec28a14cb5dccde5a available locally.
The test archives its sources, LICENSE and NOTICE under target, verifies
identical library bytes and runs [the second entry](mill_budget.vva)
with only a stdout grant. Empty artifacts fit even at zero remaining room.
A failed reservation changes neither used bytes nor accepted item count.

Stage 31 accepts adaptive in place of crop. The stored cost closure
penalizes Up by one eighth of the preceding raw row’s sum of absolute
signed bytes, rounded down. Ties prefer None, Sub, then Up. The first
row of each rectangle starts independently with None or Sub. The output
size and staging limits are unchanged.

Stage 32 stores an iterator over the held grayscale pass row in a crop
reader. A first sample and a separate continuation share a bit cursor,
including at an unaligned origin and across a byte boundary.

Stage 33 adds locate X Y WIDTH HEIGHT [READ] to stream.vva with the same
output as crop. For inflation failures it reports the consumed file offset
(the next byte), even across split IDATs. Chunk CRC errors report the
first checksum byte. Other envelope and argument errors keep their usual
positions. The ordinary crop path still reports logical row or stream
positions through the same [conversions](validation.vva).

For stage 34 add --grant threads=2 to the stage.vva command for adaptive
filter costs. The default width is one. Both bands read the held samples,
including a shared row at the split, and write disjoint cost slices.
The stored scoring closures run after the join. The test compares exact
rows at both grants and samples Linux /proc tasks on a larger native
case. A second task is evidence of scheduling, without a speed claim.

Stage 35 requires a sealed Validated region for staged rendering.
Its constructor checks the inflated length, checksums, IEND and EOF.
Even a free function alongside it cannot construct this value from
provisional pixels. A malformed source returns an ordinary input error.

Stage 36 checks [exclusive ends](bounds.vva) in source samples,
before scaling or packing. Left plus width must fit the source stride.
The result must be the same sum. Invalid requests still report crop.x
before reaching the checked operation. Isolated calls in the checker
exercise the located precondition and a byte-rounded result.

Stage 37 accepts indices in place of crop for indexed input. It retains
one byte per requested index, preserves bit depth, PLTE order and the
exact optional tRNS payload, and emits Adam7 with zero row padding.
Empty passes have no filter byte. Other colors report indices.color.
Both byte budgets include palette framing. The result can be reopened
as indexed data without assigning new indices to duplicate colors.

Stage 38 adds cleanup a (or b) to stage.vva with the usual grants.
Use it only with exclusive control of that idle slot, after its writer
has exited. It removes just the private name and syncs the directory
even on a repeated request. Retry cleanup.sync after regaining exclusive
control. An existing image.png always remains in place. The test kills
one ready crop writer while both wait before rename, checks both files,
then exercises cleanup and no-replace retry in fresh processes.

Stage 39 passes a sealed slot to the export and cleanup helpers.
Only the slot parser constructs it. Trying to construct a slot for
image.png inside the cleanup function must fail with E_SEAL.

Stage 40 accepts packed in place of crop for 1-, 2- or 4-bit grayscale.
The held iterator returns source levels directly for Adam7 repacking.
Other formats report packed.format. As in indices mode, the stored
blocks contain filter zero, zero pad bits and no bytes for empty passes.

Stage 41 reports the directory sync errno after cleanup. The checker injects
errno 5 after unlink and retries in a fresh process with the slot absent.
The published name and the peer slot must keep their bytes.

Run the two-selection demo below from the repository root with the same
compiler and p variables. It compares the reopened samples with the
corresponding two pieces of the known right-edge crop.

~~~sh
mkdir -p target
work=$(mktemp -d "$PWD/target/png-packed.XXXXXXXX")
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stage.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    --grant root="$work" -- export a 11 256 256 packed 120 5 9 4 120 1 9 4 \
    < "$p/fixtures/wide.png"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stream.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    < "$work/image.png" > "$work/result"
{ tail -c 36 "$p/fixtures/right.gray"; head -c 36 "$p/fixtures/right.gray"; } > "$work/want"
cmp "$work/result" "$work/want"
rm "$work/image.png" "$work/result" "$work/want"
rmdir "$work"
~~~

Stage 42 compares grayscale and truecolor tRNS keys before scaling or
narrowing. Live and staged output adds an alpha channel (gray-alpha or
RGBA), preserving hidden color and both bytes at depth 16. Packed gray
expands to gray-alpha at depth 8. The packed output mode rejects a key
with packed.format to avoid losing transparency. Reproduce the one-byte
Adam7 reads and verify staged exports with the same compiler as above.

~~~sh
nice -n 19 ionice -c 3 python3 -B examples/programs/pngstream/check.py native --stage 42 --controls
~~~

Stage 43 reports trns.range at the offending channel before staging.
A bad final CRC still prevents publication after the last selected row.
For two independent files run export twice on the same input with separate
root grants, selections and budgets. A completed first export stays in
place while the second is retried under a fresh root. The test kills the
second process at the pre-rename barrier and compares the complete pending
bytes to the retry. The abandoned private slot needs cleanup at the old
root after its writer exits. This tests process interruption only.

Stage 44 checks borrowed pass ranges, empty passes and padding after
dropping the plan. The loop infers collect's type. The checker also
tries the nested map, explicit named region and a dangling local owner
in temporary source copies. The first two record compiler limitations.

Stage 45 keeps a concrete selector, including empty and out-of-bounds
suffixes. The sealed row crosses a module boundary. The checker compares
matching with Result::ok and tries storing the selector as a dyn Fn.
The same-module free function must also fail to construct a row directly.

Stage 46 reuses the same row buffer on continuing loop paths. Both exits
and the explicitly scoped variant check the second and third iterations.
Moving a write before the last read must still conflict.

Stage 47 archives Build Mill at 20d086003bf4949b6edcf3b27ef8cc86c07ad274
from the local Git object store. The checker verifies ready.vva, LICENSE
and NOTICE against that commit. The standalone adapter requests only out
and runs two ticket types at five pass masks and three batch widths.
It checks the complete admission order and every skipped count.

Stage 48 resumes the lazy ticket adapter across four calls for each batch
width. The error at the second ticket is converted with From and ?.
The following item still arrives. A Band ticket cannot fill a Vec of usize.

Stage 49 scores None, Sub and Up in two host-free arms under threads.run.
The seam probe uses args, out and threads=1 or threads=2. It splits only
the output. Width two also runs a repeated native child for task sampling.
The mutation omits the preceding row only when writing an Up residual at
the split. Pillow must reconstruct 181,5,161,7,141 there instead of
91,3,81,4,71. The tied all-zero row still selects None and decodes exactly.

Stage 50 repeats a seed-29 tile of four 13-pixel rows ten times. The
2-bit indices, PLTE, partial tRNS, padding and filter cycle stay fixed.
The driver records the complete RGBA answer, sizes, elapsed seconds and
Linux wait4 peak KiB. Trial zero warms each size. The interpreter reads
IR, the native route runs a fresh executable. Both include process
startup and file I/O. IR and native builds have separate records.

Stage 51 times inflate with Adler verification, row restoration, Adam7
unpacking and scattering, and packing a crop excluding the outer columns.
The phase probe takes input, out and clock. The driver supplies width,
height, repetitions (one byte each) and a zlib stream, under 4096 bytes.
It compares every phase output in six batches including warmup. The four
little-endian u64 durations are nanoseconds. Only the native job also
uses 200 iterations to reduce timer noise.

Stage 52 isolates construction of the fixed literal code-length histogram
in [puff.vva](puff.vva). Replace one count call with the sixteen fixed
bin counts. The checker compares every bin across six batches of sixteen
tables on both engines, with clock and out. The first batch warms up.

Stage 53 compares the original inflater with a scratch variant using the
fixed histogram for 288 literal lengths. Dynamic literal tables have at
most 286. Compare both shapes from stage 51 with 19×7 and 13×40, checking
every output. For repeated rows a second build removes all five clock
reads. Its process time includes startup and output. Linux wait4 also
counts pre-exec resident pages inherited from the test harness, so its
peak is an upper bound on executable memory. These small shared-host
measurements have no speed threshold.
