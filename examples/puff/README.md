# puff

This translation of Mark Adler's C inflater shows how valvalia can decode a
borrowed DEFLATE stream with bounded output and no I/O authority.
The check must reject a decoder that treats a distance equal to the bytes
written as too far back. A match one byte back can turn one A into 259.

[puff.vva](puff.vva) translates [puff.c in zlib 1.4](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/contrib/puff/puff.c)
under the [zlib licence](LICENSE). It reads one raw DEFLATE stream with
stored, fixed or dynamic blocks. The code follows puff's bit-at-a-time
Huffman decoder and returns errors through `Result`. The C program uses
a nonlocal jump for exhausted input.

## Try it

From the repository root with a [built compiler](../../README.md#bootstrap-and-use),
unpack a tar archive and compare every byte with gzip.

```sh
target/valvalia build examples/puff -o target/puff-tool
target/puff-tool gzip < tools/fixtures/programs-package.tar.gz > target/package.tar
gzip -dc tools/fixtures/programs-package.tar.gz | cmp - target/package.tar
target/valvalia test examples/puff --jobs 1
```

The [entry](main.vva) buffers standard input and writes decoded bytes to
standard output. Only the entry handles arguments, streams and exit status.
`raw [LIMIT]` and `gzip [LIMIT]` take an output limit in bytes, defaulting
to 64 MiB. A failure exits with status 1 and prints the numeric error to
standard error without writing partial output. The separate [gzip
wrapper](gzip.vva) accepts one member, checks optional header fields, CRC32
and size, and reports -12 for framing errors or extra members.

`scan` takes raw input and prints the puff code, input count and output
count, even on error. It retains no expanded bytes. For example, this
prints `0 4 259`.

```sh
printf '\163\034\005\000' | target/puff-tool scan
```

The library function `puff(source, limit)` declares `#[authority()]`.
Pass `None` to scan or `Some(n)` for a growing vector bounded by `n`.
A successful decode stops at the first stream and counts the byte holding
its last bit. Negative codes -1 through -11 preserve puff's error and
progress counts. On insufficient output space (1) or input (2), counts
retain the supplied lengths, with zero output length for a scan.

## Compare with C

The [external check](check.py) uses Python 3 and a C compiler on Linux.
Download the pinned sources and fixtures into the ignored build directory.

```sh
mkdir -p target/puff
base=https://raw.githubusercontent.com/madler/zlib/99623ef7097352da7993ba614161fd6a311e046e/contrib/puff
for file in puff.c puff.h Makefile zeros.raw; do
    curl -fL "$base/$file" -o "target/puff/$file"
done
python3 examples/puff/check.py target/valvalia
```

The check verifies the input digests and builds the original C function
without changing its defaults. Both engines scan and decode 24 raw streams,
including all 19 hex inputs from the upstream Makefile and `zeros.raw`.
They exercise every puff return code. Eight gzip files from this repository
supply 140,715 decoded bytes of patches, program output, samples and a tar
archive. Each engine must match both C puff on the payload and Python gzip
on the whole file.

The check also changes `distance > written` to `distance >= written` in a
temporary copy. That copy must give -11 for the valid four-byte example
above. The 77 checks include the mutant, an output limit one byte too
small, optional header fields and four damaged gzip inputs.
