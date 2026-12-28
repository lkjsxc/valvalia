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
  Positions skipped over by matches also enter the chain.
- `expand DATA LENGTH DISTANCE` appends a single overlapping match and
  returns the full output with compact runs. This and `unstore` limit
  output to 131072 bytes. Limit and distance errors give output byte offsets.
- `codes LENGTHS SYMBOLS` returns packed bytes, bit count and decoded symbols. Trees must fill the code space or assign one symbol a one-bit code.
