# Deflate Pair

Run at the repository root with a prebuilt valvalia, Python 3 and rustc on PATH.

```sh
export VALVALIA_COMPILER=target/valvalia
p=examples/programs/deflatepair
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/check.py" "$engine" --through 13
done
```

Each input line is a command and whitespace-separated arguments. Bytes use
lowercase hex or `-` for empty. A response is one line. Failures read
`err NAME OFFSET`. Bit positions start at zero. Truncation reports the first
missing bit. At most 600000 bytes fit on a line, excluding the newline.
A longer record stops the driver. The first byte string accepts groups
joined with `+`, including a repeated byte such as `41*65535` (decimal
count). Expansion stops at 300000 bytes. This keeps transport out of
the large stored-block tests.
The plain input limit for compression, costs and match traces is 131072
bytes. Inspecting a trace or table can produce a longer reply than an
input record. Commands take exactly the listed number of fields.

## Inspection commands

- `pack DATA` takes triples of width (0–16) and little-endian u16. It returns
  packed low bits, bit count and any incomplete triple.
- `read DATA WIDTHS` returns little-endian u16 words, bit count and suffix
  after the partially consumed byte. Each width occupies one byte.
- `store DATA` and `unstore DATA` work on aligned stored blocks. Replies
  compact runs of at least 32 bytes using the same repetition syntax.
- `matches DATA` shows the greedy parse as pairs of little-endian u16
  values. Distance zero marks a literal. Otherwise the first value gives
  length. The encoder searches the 64 most recent positions with the same
  three-byte hash within 32768 bytes. Ties prefer the nearest source.
  Skipped positions enter the chain whenever later searches need them.
  For an exactly periodic suffix whose last period has distinct hash
  buckets, every first probe reaches the same distance. In that case
  the parser can emit the remaining matches directly.
- `expand DATA LENGTH DISTANCE` appends a single overlapping match and
  returns the full output with compact runs. This and `unstore` limit
  output to 131072 bytes. Limit and distance errors give output byte offsets.
- `codes LENGTHS SYMBOLS` returns packed bytes, bit count and decoded symbols. Trees must fill the code space or assign one symbol a one-bit code.
- `fixed DATA` emits a final fixed block and its unpadded bit count.
  `fixed-trace TOKENS` uses validated tokens in the format from `matches`.
  `inflate DATA` decodes raw DEFLATE with the same output cap as `unstore`.

The overlap control uses a literal A followed by length six at distance
one. It compares the same request and Rust oracle against the normal
decoder and a scratch copy that zeros the source past the old end.

```sh
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/overlap.py" "$engine"
done
```

## Dynamic trees

`dynamic DATA` emits a single final dynamic block, unpadded bit count,
the concatenated literal and distance code lengths (one byte each) and
the token trace. HLIT and HDIST in the stream determine the split.
`limit-tree FREQ` accepts one to 286 little-endian u16 weights, at
least one positive, and returns the corresponding code lengths.

Sorted leaves and a queue of merged nodes give the shortest unconstrained
tree. Equal weights use leaf order first, then merge order. When a depth
exceeds the bound, round positive weights up after halving and rebuild.
Equal weights eventually fit. This trades optimality for a simple bound
of 15 bits for the payload and 7 for the header. Runs cross the split
between payload alphabets. Use 18 for 11–138 zeros, 17 for 3–10 zeros
and 16 for 3–6 copies following a nonzero length. Emit shorter residues
literally. The decoder also accepts 16 after zero. Empty payloads still
get an end marker. The encoder assigns a dummy distance code when there
are no matches. The decoder accepts an empty distance alphabet only if
the block never calls for a distance.

## Block choice

`raw DATA MODE` accepts up to 131072 bytes and returns DEFLATE bytes.
MODE is `stored`, `fixed`, `dynamic` or `auto`. Auto uses one greedy
parse for both coded alternatives. `cost DATA` reports stored, fixed and
dynamic bits, the chosen type (0, 1 or 2), then its bytes. Costs start
at bit zero and include headers, repeat extras, alignment before LEN,
match extras and the end code. Padding after the final coded block is
excluded. A tie goes to the smaller type number. Stored payloads split
every 65535 bytes, each with its own 40-bit overhead. There is no search
for a globally optimal parse or block partition.

## Zlib members

- `zip DATA MODE` wraps the selected raw encoding with 78 01 (32 KiB
  window, no preset dictionary) and a big-endian Adler-32.
- `unzip DATA LIMIT STRIDE` validates one member in fragments of STRIDE
  bytes (1–300000). LIMIT (0–131072) is the maximum expanded byte count.
  These arguments are decimal. Replies compact runs just like `expand`.
  A stored block or match exceeding LIMIT fails before appending any of
  its bytes. A smaller CMF window further restricts distances.

The driver holds one whole input record in memory. Fragments are borrowed
slices grouped in batches of 64. The collector validates the header and
assembles the compressed body and trailer even across fragment boundaries.
Inflation runs on that bounded body after all
fragments arrive. The decoder accepts multiple blocks
within the member and rejects trailing bytes. Frame errors identify byte
positions in the member. DEFLATE errors identify bit positions in the body,
except tree errors (width or symbol) and output errors (byte counts).

## PNG exchange

The stage 10 check emits fresh IR from the sibling
[PNG Stream](../pngstream/README.md) and runs its `encode rgb 8 5`
and `decode 3` commands with grants `args input out errors status threads=1`.
It checks PNG lengths and CRCs, concatenates IDAT, decodes the joined
member with a one-byte stride and compares filter-zero scanlines with
Rust. In the other direction, Python creates new seven-byte IDAT chunks
for each of the four encoding policies. Rust checks the filter byte of
each row and supplies the expected RGB bytes for the PNG decoder.

## Timing

The stage 11 check also runs [speed.vva](speed.vva) with `input out clock`.
It accepts one binary payload (up to 131072 bytes) on stdin. It writes
a line with encode nanoseconds, decode nanoseconds, member size and
decoded size, then the member and the decoded bytes. The clock covers
the automatic block decision and zlib framing on encode and a 4096-byte
stride on decode. Compilation, process startup and I/O are excluded.
Each sample is one observation on a shared host.

```sh
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B "$p/timing.py" "$engine"
done
```

The inputs are 32 repeated rows, 24 chunks of seeded random bytes
interleaved with repeated text, and 132 copies of the byte alphabet
(33 KiB). The harness compares the original bytes with all three
decodes by valvalia, Rust and Python zlib. The timing entry is separate
so the record driver never needs a clock grant.

## Ownership controls

Stage 12 sends the same [source pairs](fixtures/loans) to valvalia
`check` and `rustc --edition=2021 --emit=metadata`. Each error must be
accompanied by the expected diagnostic and each `_ok` twin must compile.

| Invalid operation | valvalia | Rust | Change in the twin |
| --- | --- | --- | --- |
| Read a bit slice after growing its vector | E_BORROW | E0502 | Borrow after growth |
| Return an entry from a local table | E_BORROW | E0515 | Borrow the caller's table |
| Hold two exclusive references to the same window slot | E_BORROW | E0499 | Split into disjoint ranges |
| Read a writer after consuming it | E_MOVE | E0382 | Read the returned bytes |
| Keep a callback borrowing an expired chunk | E_BORROW | E0597 | Move the chunk into the callback |

## Independent members

`batch DATA MODE BUDGET` processes up to 128 independent members.
Each input and output is a concatenation of four-byte little-endian
lengths followed by exactly that many bytes. A zero-length payload is
an empty member. `-` gives an empty batch. Use a compression mode for
plain inputs or `decode` for zlib inputs. BUDGET is the maximum combined
reply size, including length prefixes, from 0 to 300000 bytes. Each
plain member is limited to 131072 bytes. A failure publishes one error
for the entire batch. Prefix and member-size errors give offsets in the
input. Member errors and budget failures identify zero-based members.

Two arms share one immutable request and hold their own results until
the join. Each arm can retain up to one BUDGET of member data plus working
storage for the current member. A collector at the join applies the combined
budget and publishes in input order. `serial` uses the same division with
sequential calls. The stage 13 check compares both replies with individual
`zip` calls and asks Rust to decode each result. On Linux the native test
also samples the built program's own task directory in `/proc` to check
that a second task is present while processing repeated batches.

### Direct invocation

```sh
printf '%s\n' 'batch 00000000020000004142 auto 100' 'inflate 73840000' |
    nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" \
    --engine native --grant input --grant out --grant threads=2
```

Expected responses are

```text
0800000078010300000000010a00000078017374020000c60084
41414141414141
```

The driver needs `input` and `out`. Add `threads=2` for two arms on a
native host. Without the grant, or under reference execution, the same
program can run sequentially. Use `--through N` to stop at any check stage
from 1 to 13. The Python checks use temporary paths under `target/`.
No compiler or library build is needed.
