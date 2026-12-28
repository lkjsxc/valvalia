# Glyph Scan

A fixed-point outline rasterizer for a small byte font. The renderer reads one GP1 page on standard input and writes a binary P5 grey image on standard output. It needs only the two stream grants. No host fonts or font libraries are involved.

From the repository root, set `VALVALIA_COMPILER` to a valvalia executable with its embedded library. Use Python 3 and a Rust compiler supporting edition 2021.

```sh
p=examples/programs/glyphscan
mkdir -p target/glyphscan
python3 -B "$p/fixtures.py" >target/glyphscan/sample.gp
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out \
  <target/glyphscan/sample.gp >target/glyphscan/page.pgm
```

Replace `native` with `interpreter` for the same output. The sample uses 43 × 33 pixels, three sizes, fractional origins and partially clipped lines.

## GS1 font

All multibyte numbers are little-endian. Offsets are absolute byte indices within the font. The three tables partition the bytes after the ten-byte directory.

| Field | Encoding |
| --- | --- |
| Signature, glyph count | ASCII GS1, u8 in 1..255 |
| Map, glyph, kerning starts | Three u16, first is 10 |
| Map | Sorted distinct (byte, glyph index) pairs, two u8 each |
| Glyphs | One per index, in order. u8 advance in 1..64, u16 command length, then commands |
| Kerning | Triples of u8 left index, right index and adjustment plus 16. Sort by right then left. No duplicates. Adjustment in −16..16 |

Glyph zero is the fallback. Each em has eight design units. X increases rightward, Y downward. Each point is a pair of u8 coordinates in 0..32. A contour begins with opcode 0 and a point. Opcode 1 takes an endpoint, 2 takes a quadratic control and endpoint, and 3 closes back to the start. No implicit close. A glyph can have zero or more contours. The file fits 65,535 bytes.

## GP1 page

| Field | Encoding |
| --- | --- |
| Signature | ASCII GP1 |
| Width, height | Two u16 in 1..4096 |
| Background intensity, block count | Two u8 |
| Embedded GS1 | u16 byte length and exactly that many bytes |
| Blocks | The declared number of consecutive records below |

A block contains these fields in order.

* Two signed i16 pixel coordinates for the first line's top left, then u16 positive measure in pixels.
* Six bytes giving pixels per em (1..63), positive line spacing in pixels, extra advance in 1/64 pixel for nonspaces, alignment (0 left, 1 right, 2 centre, 3 justify), ink intensity and opacity.
* A u16 byte count and that many text bytes. Total text across blocks is at most 65,535 bytes.

LF starts a new paragraph, preserving empty paragraphs. ASCII space allows wrapping. Leading and trailing spaces are discarded and internal spaces preserved. Runs break before the first overflowing advance, preferring the last space. One oversized character still advances to the next line. Pair adjustment resets on a break. Centre offsets truncate toward zero. Justification distributes spare 1/64 units over spaces from the left, except on the final line. Blocks paint in input order. Intensities range from black 0 to white 255. P5 output has maxval 255.

A malformed GP1 page gives `error CODE OFFSET` on stdout before image output. Decode offsets are zero-based page bytes. Codes 1–8 identify short font header, magic, directory, mapping, glyph record, opcode sequence, coordinate and kerning record. Code 21 covers text length, 22 alignment, 23 dimensions, 24 short fields, 25 block metrics and 27 trailing data. Other failures can report a row, slot or glyph index. The GSQ prefix is reserved for the fixture driver, which reads u16-length-prefixed fonts and emits a binary transcript.

## Arithmetic and limits

The pen has six fractional bits and the affine matrix has sixteen. Both have signed 32-bit payloads. Operators return an option on overflow or division by zero. Products, quotients, midpoint splits and affine results round ties to even. Quadratic subdivision stops at second differences of at most 16 raw units on both axes before projection. The tolerance applies to each rounded subcurve in design coordinates.

Coverage is exact for the resulting polygonal segments. Each row splits at vertices and segment intersections. Within a strip, ordered crossings determine where winding switches between zero and nonzero. Each boundary contributes a signed integral of the area on its right. Only the final pixel sum is clamped, then scaled to 255 with half-up rounding. Source-over blending divides by 255² once. Rectangles can use interval overlap directly.

Masks fit 256 × 256 pixels. A row admits 128 nonhorizontal edges. Rational components must stay below 2⁶² in magnitude after reduction. The scanner reports code 10 for an unrepresentable area, 11 for an unbalanced contour and 12 for a scan limit. Dense intersections can be expensive. Input is held in memory. The GP1 reader stops after 134,651 bytes plus a one-byte overrun probe (code 30). Code 31 reports a stream read error with errno. The tests use small files and do not establish throughput for arbitrary outlines.

Each cache belongs to one face. Entries are keyed by index, size and horizontal phase. Generation checks invalidate handles after LRU replacement. Both compilers reject a second mutable fill while an earlier borrowed mask remains live. Page layout therefore stores keys. The two-phase strip fills both entries before reading them.

## Verification

Run checks serially because they use the same scratch directory. The checker writes expected and actual bytes under `target/glyphscan`. It requires `VALVALIA_COMPILER`, Python 3 and rustc on PATH.

```sh
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B examples/programs/glyphscan/check.py "$engine" --through 13
  nice -n 19 ionice -c 3 python3 -B examples/programs/glyphscan/mutation.py "$engine"
done
```

The stages cover fixed arithmetic, font validation, flattening, transforms, winding, caching, pen positions, line breaking, blending, pages, speed, compiler controls and threaded bands. Earlier stages use a scratch entry with later probe calls omitted. Python computes integer and fractional answers. The independent Rust model clips fixture polygons against each cell and subtracts the known rectangle overlap. It is specific to these contours. The mutation check changes only the accumulator assignment in a scratch copy. The hole must change at indices 6, 7 and 8 from zero to 255.

The speed check uses a unit-square dot at 4, 6 and 8 pixels per em, alternating horizontal phases 0 and 8. For each size it produces 200,000 two-byte cells per policy. The uncached path computes each intersection. The cached path fills two masks and repeats the four-byte pattern by doubling a prefix. Both write every output byte for comparison. The clock covers strip generation including cache setup, excluding validation of the font file, output buffer allocation and stream writes. Times are nanoseconds. This measures repeated marks only. A shorter diagnostic run uses `python3 -B examples/programs/glyphscan/speed.py interpreter 20`.

Use `--through 11` for the full timing workload. Later cumulative stages distribute 200,000 glyphs per cache policy across the three sizes (66,667, 66,667 and 66,666). This also exercises a final half-period in the cached copy loop.


## Row bands

The parallel entry takes a u16 band height (1..4096) followed by a GP1 page. On Linux x86-64 the width-two grant lets the caller and one worker paint two adjacent bands. The final unpaired band runs alone. The interpreter supplies the sequential reference semantics. Use the sample generated above.

```sh
{ printf '\007\000'; cat target/glyphscan/sample.gp; } >target/glyphscan/bands.in
"$VALVALIA_COMPILER" run examples/programs/glyphscan/bands.vva --engine native \
  --grant input --grant out --grant threads=2 \
  <target/glyphscan/bands.in >target/glyphscan/bands.pgm
cmp target/glyphscan/page.pgm target/glyphscan/bands.pgm
```

The schedule groups at most 32 draws per pass. A fill refreshes each touched entry, so no touched key can become the least recently used victim while there are fewer distinct touched keys than slots. The pass then borrows the masks, groups intersecting stamps by band and writes disjoint row slices in parallel. Each pixel sees the original draw order. Both arms join before the cache is mutable again. The check uses heights 7 and 16 with an odd number of bands and a short final band.
