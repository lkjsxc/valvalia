# BLAKE3 on a stream of messages

This program shows whether valvalia can run the portable Rust BLAKE3
reference **unchanged** on both engines while a caller supplies a message
in pieces and requests two different output lengths from the same state.

The [existing stream example](../../blake3/README.md) prints one ordinary
digest. Here each record specifies its mode, public test parameters, update
size, output size and bytes. A fresh hasher per record must produce the
32-byte digest followed by the requested number of output bytes.

## Independent answers

Use the BLAKE3 team's [reference source][source] and [official vectors][vectors]
at revision `5598db50296ffeb363f7fe37e81c99fa5eb35121`. Fetch them outside
the checkout and verify SHA-256 before use. The team [offers][terms] CC0 1.0,
Apache-2.0 and Apache-2.0 with LLVM exceptions. Use [CC0 1.0][cc0] here.

| File | SHA-256 |
| --- | --- |
| reference_impl.rs | `6e89a18be72e3c4d838644e1796e04d896cb4a16bd7bb803d4380d7a363fbfd2` |
| test_vectors.json | `dcb91ea8accc77e6d6e632af7cdc1a99a9f3ae78cf648da595c7d064db32f624` |
| LICENSE_CC0 | `a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499` |

For every published length, byte `i` is `i % 251`. Read the public key and
context from the JSON. For each of the 35 inputs check `hash`, `keyed_hash`
and `derive_key` against the first 32 bytes and all 131 bytes of the
corresponding published answer. Check all 105 pairs in Rust as well as
in native and interpreted valvalia. For generated binary messages near
block and chunk boundaries and across uneven trees, use the original
compiled by rustc with one update per message as the oracle.

## Wrong caller to catch

A caller consumes the last short piece of a message but updates only on
full pieces. With 1024-byte updates the official 1024-byte input must still
pass. The 1025-byte input must incorrectly reproduce the 1024-byte answer
and fail comparison in all three modes, even though the output size is right.

[source]: https://github.com/BLAKE3-team/BLAKE3/blob/5598db50296ffeb363f7fe37e81c99fa5eb35121/reference_impl/reference_impl.rs
[vectors]: https://github.com/BLAKE3-team/BLAKE3/blob/5598db50296ffeb363f7fe37e81c99fa5eb35121/test_vectors/test_vectors.json
[terms]: https://github.com/BLAKE3-team/BLAKE3/blob/5598db50296ffeb363f7fe37e81c99fa5eb35121/README.md#licenses
[cc0]: https://github.com/BLAKE3-team/BLAKE3/blob/5598db50296ffeb363f7fe37e81c99fa5eb35121/LICENSE_CC0
