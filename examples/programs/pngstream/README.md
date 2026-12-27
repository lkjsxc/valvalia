# PNG Stream

This example reads one bounded byte stream from stdin. Successful commands
write only the requested bytes to stdout. A failure writes the operation and
one decimal position to stderr and exits with status 1. The program validates
the entire input before publishing output.

From the repository root with a [built compiler](../../../README.md#bootstrap-and-use)
and Python 3 with Pillow, run the following in Bash.

```sh
export VALVALIA_COMPILER=target/valvalia
p=examples/programs/pngstream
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

- `encode rgb WIDTH HEIGHT` or `encode rgba WIDTH HEIGHT` reads exactly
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
  number. `filters` counts rows using filters 0 through 4 in that order.
- Optional FRAGMENT (1..262144) splits the input into borrowed slices that
  the reader must traverse separately, including across lengths and CRCs.
  Omit it for a contiguous borrow. Both modes buffer the bounded input.

Input is limited to 256 KiB, each dimension to 1..128, depth to 8, interlace
to none, compression and filter methods to zero. The largest filtered stream
is 65,664 bytes. The zlib window must be 32 KiB with no preset dictionary.
Stored, fixed and dynamic DEFLATE blocks are accepted. Text chunks (tEXt,
iTXt, zTXt) are CRC-checked and discarded without interpreting the payload.
Color types 2 (RGB) and 6 (RGBA) may carry a suggested PLTE. Type 3
(indexed) requires PLTE with 1..256 entries. It may have one tRNS with
1..entry-count bytes, after PLTE and before the first IDAT. Remaining
entries are opaque. Other ancillary types, including color transformations,
are refused. Inspection reports source offsets and sizes before expansion.

The [indexed fixture](fixtures/indices.png) includes a one-byte IDAT, an
empty IDAT and a split Adler-32. Compare the complete result to the
[36 expected bytes](fixtures/samples.rgba).

```sh
pngstream decode 1 < "$p/fixtures/indices.png" > target/indices.rgba
cmp target/indices.rgba "$p/fixtures/samples.rgba"
```

## Failure positions

All positions start at zero. Container errors give file offsets, usually
the start of the offending field or chunk. Zlib and DEFLATE positions count
bytes in the joined IDAT payload, with decoder failures giving the consumed
prefix length. Row errors refer to the filtered stream. A bad palette index
names a packed pixel position. Size and dimension errors give the observed
value or the first excess byte. Argument errors give the argument index or
argument count. No partial pixel buffer or listing escapes on a parse error.

## Provenance

[puff.vva](puff.vva) and its [license](LICENSE) come unchanged from
`b106cebad2ccf475daae42dba259a14234b24eed:examples/puff/`. That module
translates Mark Adler's puff.c from zlib 1.4 and retains its copyright notice.
The wrapper passes the exact filtered size as the output limit and checks
the returned code, consumed bytes, produced bytes and Adler-32.
