# Nayuki QR Code generator

This [MIT-licensed](LICENSE.nayuki) translation of [Project Nayuki’s C generator](https://github.com/nayuki/QR-Code-generator/tree/9a217d443937f60cc56c1458c39a211d7f2d3af5/c)
uses two caller-owned buffers. For version 1, 56 bytes hold a 21 × 21 grid
and one more byte holds its size. [The fixed call](fixed.vva) takes two
exclusive borrows of exactly 57 bytes. The compiler rejects passing the
same buffer twice or rounding either length down to 56.

## Encode bytes

From the repository root with a built compiler, run

```sh
printf 'valvalia' | target/valvalia run examples/qr > target/symbol.bin
```

The [program](main.vva) accepts up to 2,953 bytes, including NUL. It picks
the smallest version from 1 through 40 at level L, raises error correction
as far as that version allows and chooses the mask with the lowest penalty.
Exit 1 means too much input and exit 2 means a read error. Both leave stdout
empty. A successful record starts with the side length. Read modules left
to right, top to bottom, starting at bit zero of the next byte. Rows have
no padding. Unused high bits of the last byte are zero. The record excludes
the quiet zone around a printed symbol.

## Use the library

[qr.vva](qr.vva) needs no grants. For a maximum version `V` in 1 through 40,
`workspace(V)` computes `1 + ((4*V + 17)² + 7) / 8` with integer division.

- `encode_binary::<V>` reads the first `len` bytes of the input array and
  reuses it for codewords and the map of reserved modules. `binary` takes
  a runtime maximum and checks both slice lengths before encoding.
- `encode_segments` reads numeric, alphanumeric and byte slices, mapped
  13-bit Kanji values and ECI assignments. A `Scratch(start, len)` segment
  denotes bytes already in the scratch buffer. Two such ranges may overlap.
  All input is consumed before the first scratch write. For the other modes
  callers supply ordinary values and the encoder packs the bits. `text_segment` chooses a single mode for a byte
  slice. For the C text encoder’s empty string, pass zero segments.
- `Options` selects the minimum version, level (0 through 3 for L, M, Q, H),
  mask (0 through 7 or −1 for automatic) and whether to boost the level.
  A successful `Symbol` borrows only the active output bytes. Its private
  field prevents constructing one from arbitrary storage. Failure returns
  `None`. Treat both workspaces as scratch on failure.

## Reproduce the comparison

```sh
python3 examples/qr/check.py target/valvalia
python3 examples/qr/check.py target/valvalia --upstream /path/to/QR-Code-generator/c
```

The first command uses [frozen C records](expected.hex), one per line.
The second also [checks four source hashes](upstream.sha256), runs all 521
upstream C tests and [rebuilds the records](reference.sh) with a C99 compiler.
[reference.c](reference.c) uses the public size and module accessors and the
original segment demo with its display function replaced by a record writer.
A refusal contributes only a zero byte. The checker never compares failed
buffers or unused workspace bytes.

[The same cases](cases.vva) on both engines cover 32 records with 52,958
active modules per engine. They include all masks and automatic selection
with boosting on and off, the 17/18-byte version 1-L boundary, a version
change, versions 7 and 10, the 2,953/2,954-byte boundary and all six outputs
of the silver, golden and Madoka segment demos. [58 translated C vectors](qr/units.vva)
also check capacities, raw module counts, divisors and segment payloads.

The check changes a temporary copy to require spare space after all four
terminator bits. At version 1-L the 12 header bits, 136 payload bits and
four terminator bits exactly fill 19 codewords. The changed encoder refuses
17 bytes on both engines, so the very first record differs. Separate
compiler checks reject aliased arrays, a short array, overwriting a live
symbol and [constructing a symbol directly](forge.vva).
