# BLAKE3 in batches

[The caller](main.vva) hashes a sequence of binary messages on standard
input. Each message has its own mode, update size and output length.
Only the four standard stream and exit capabilities are granted.
[Purpose and upstream pins](PURPOSE.md) · [Single digest as hex](../../blake3/README.md)

## Run from the repository root

Use a [built compiler](../../../README.md#bootstrap-and-use), Python 3.9+
and rustc with the 2021 edition. The [preparation step](prepare.py)
checks three SHA-256 pins and stages files in a new directory outside
the checkout. The original Rust source becomes both `reference_impl.rs`
and `reference_impl.vva`, byte for byte. To stage again offline, add
`--from-dir PREVIOUS_DIRECTORY` to the preparation command.

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
p=examples/programs/blake3
b=$(mktemp -d "$HOME/valvalia-blake3.XXXXXXXX")/work
python3 -B "$p/prepare.py" "$b"
"$VALVALIA_COMPILER" check "$b/main.vva" --no-store
rustc --edition=2021 -O "$b/reference.rs" -o "$b/reference"
"$VALVALIA_COMPILER" ir "$b/main.vva" --no-store -o "$b/main.vvair"
"$VALVALIA_COMPILER" build "$b/main.vva" --no-store -o "$b/native" \
    --grant input --grant out --grant errors --grant status
```

For example, hash `abc` in two updates of two bytes and one byte.
Request just the default digest by setting the extra output length to zero.

```sh
python3 -c 'import struct, sys; sys.stdout.buffer.write(struct.pack("<BBHHI", 0, 0, 2, 0, 3) + b"abc")' |
    "$b/native" |
    python3 -c 'import sys; print(sys.stdin.buffer.read().hex())'
```

## Records

Each ten-byte header uses little-endian unsigned integers. The parameter
and message follow it directly. Use public test data for this example.

| Offset | Bytes | Meaning |
| --- | --- | --- |
| 0 | 1 | Mode 0 for hash, 1 for keyed hash, 2 for key derivation |
| 1 | 1 | Parameter length, respectively zero, 32 key bytes or 0–255 UTF-8 context bytes |
| 2 | 2 | Update size in bytes, 1–4096 |
| 4 | 2 | Extra output length in bytes, 0–4096 |
| 6 | 4 | Message length in bytes |

Each reply consists of the 32-byte digest followed by the requested
output starting at byte zero. There are no separators. The valvalia
caller keeps fixed-size buffers and completes short reads. EOF between
records succeeds. A bad or truncated record or an input error produces
`blake3: invalid or incomplete record` on stderr and status 2. Completed
replies remain on stdout. The [Rust test driver](reference.rs) buffers
one whole message so it can submit a single update.

## Check and measure

```sh
python3 -B "$p/check.py" "$b" --timings
```

The [check](check.py) compares all 105 published pairs on Rust, native
valvalia and the interpreter running serialized valvalia IR. It then uses
Rust for [129 generated answers](cases.py) with seed 20270101, including
seven ways to split a 4097-byte message in each mode. It checks empty and
malformed streams, exact output, exit status, stderr and an empty working
directory. Both engines run a temporary copy of the caller that skips a
short final update. The 1024-byte controls must still pass and all three
1025-byte answers must fail.

Omit `--timings` to skip measurements. With it, the check times 12 records
of 1024 and 1025 bytes on all routes, then all 234 records on both compiled
executables. It alternates order, discards one warmup and reports seven
wall times, the median and the median absolute deviation. Each time includes
process startup, input and output, plus IR loading and checking for the
interpreter. Compilation is separate. To use a matching external library,
supply `--library-dir PATH` to each valvalia command and to `check.py`.
