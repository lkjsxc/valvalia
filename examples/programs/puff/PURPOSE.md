# puff, before translation

This example shows how valvalia can scan a borrowed DEFLATE stream with
no output buffer, then use the measured size as an exact limit for a
second pass that writes the original bytes.

Translate the stdin path of Mark Adler's [pufftest.c](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/contrib/puff/pufftest.c)
in zlib 1.4. Reuse the [existing valvalia translation](../../puff/puff.vva)
of [puff.c](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/contrib/puff/puff.c)
unchanged, as [pngstream](../pngstream/README.md#provenance) does.
The [zlib licence in puff.h](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/contrib/puff/puff.h)
permits a marked translation with the notice preserved.

## Independent answers

Fetch the five files in that pinned upstream directory into a directory
outside the checkout. Verify their SHA-256 digests before using them.

| File | SHA-256 |
| --- | --- |
| puff.c | `4247d373526e74d9ec5ae7a81dee201133d0679f500db9726fe6e54963e7d5ae` |
| puff.h | `969b7be2a930db0cdcb19b0e5b29ae6741f5a8f663b6dba6d647e12ec60cfa8e` |
| pufftest.c | `69dc7d7d4b9c5e4b2149e37562a21c1c2622b7357b4d7bc6e3ab78e921b75367` |
| Makefile | `d9d738030464aaae354196c14fd928adf591832fce7d71ac1977c1d8d4923a4b` |
| zeros.raw | `b7b0887089f7af1f6d1e0b4c0a1e8eddd10223b23554299455c6c9be71b653a3` |

* Use the 19 hex inputs from the upstream Makefile in order. The scan
  results must be 2, 2, −2, 2, 0, −10, 2, 2, −7, −10, 0, −10, −11,
  −3, −4, −5, −8, −6 and −9. The two successes write LF and P.
* The 2,517 bytes of zeros.raw must expand to 1,234,567 zero bytes
  (SHA-256 `bd00cfe84dd349c99512a1e63ed1bda2c447a66f02968aebdc61cf15e0e2655a`).
* Keep the four additional raw cases and eight gzip payloads of the
  [earlier comparison](../../puff/check.py). Generate stored, fixed,
  dynamic, multiblock, overlapping, truncated and damaged streams.
  Include an exact output limit and a one-byte shortage.
* On the same bytes, require both engines to match C puff's return code
  and both lengths, including the unchanged arguments on a positive code.
  Compare every successful byte with the original and Python zlib. Run
  the original C stdin driver to check process status and both streams.

## Deliberately wrong version

Replace the start of every match with the position of the last byte
written, ignoring the distance. On fixed-code zlib compression of
`ABC` repeated 128 times, the wrong program should still succeed and
report 384 bytes. A full byte comparison must reject its output.
