# BLAKE3 reference

The [Rust reference](reference_impl.vva) runs unchanged in valvalia. It
updates a hash a piece at a time using fixed arrays, mutable slices and
wrapping arithmetic. The check must catch a caller that fills only the
first 32 bytes of a 131-byte output buffer.

## Hash a stream

From the repository root with a [built compiler](../../README.md#bootstrap-and-use),
run the [entry](main.vva) on standard input.

```sh
target/valvalia build examples/blake3 -o target/blake3
printf abc | target/blake3
target/valvalia test examples/blake3 --jobs 1
```

The second command prints
`6437b3ac38465133ffb63b75273a8db548c558465d79db03fd359c6cd5bd9d85`.
The entry reads at most 4096 bytes at a time and writes one lowercase
hex digest followed by a newline. A read error exits with status 1
and emits no digest. The [small tests](cases.vva) cover the empty
input and an update that starts a second 1024-byte chunk.

## Compare both engines with the published vectors

```sh
python3 examples/blake3/check.py target/valvalia
```

The [check](check.py) verifies both input files by SHA-256. It runs the
[vector driver](vectors.vva) on the native engine and the interpreter.
For each of 35 lengths from 0 through 102400 bytes, the driver supplies
the repeating input in pieces of up to 63 bytes. It tests ordinary
hashing, keyed hashing and key derivation with the public test inputs.

Each of the 105 cases must match both the 32-byte prefix and the entire
131-byte result in [the vectors](test_vectors.json). The driver also
passes a 32-byte slice of a fresh 131-byte buffer to the same hasher.
The check requires the right prefix, 99 trailing zeroes and a mismatch
with the published extended output in every case.

The BLAKE3 team published the
[reference](https://github.com/BLAKE3-team/BLAKE3/blob/5598db50296ffeb363f7fe37e81c99fa5eb35121/reference_impl/reference_impl.rs)
and [vectors](https://github.com/BLAKE3-team/BLAKE3/blob/5598db50296ffeb363f7fe37e81c99fa5eb35121/test_vectors/test_vectors.json)
under a choice of licences including [CC0 1.0](LICENSE_CC0).
Only the file extension changes from `.rs` to `.vva`.
