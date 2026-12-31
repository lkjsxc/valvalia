# Quite OK Image Format

This translation of Dominic Szablewski's C encoder and decoder shows how
valvalia can express an entire lossless image codec with borrowed bytes,
a fixed 64-pixel table and explicit wrapping arithmetic, leaving stream
access to the caller.

## Independent answers

The reference is [qoi.h at ffb2d2c](https://github.com/phoboslab/qoi/blob/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/qoi.h)
([MIT](https://github.com/phoboslab/qoi/blob/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/LICENSE)).
Keep the header and the [official test archive](https://qoiformat.org/qoi_test_images.zip)
outside the repository and verify their SHA-256 digests before use.

| File | SHA-256 |
| --- | --- |
| qoi.h | `7de6fca1a285b1c20d38f2723dec8b774eb9f144edb9710800a95feeea09375a` |
| qoi_test_images.zip | `bd557fb208222478d9eefcae59fb473d10e047fd7a8885fcff48861f86599165` |

The archive has no collective licence notice. The [format site](https://qoiformat.org/)
identifies the logo and specification as CC0. No test images are distributed here.

For all eight pairs (dice, edgecase, kodim10, kodim23, qoi_logo, testcard,
testcard_rgba and wikipedia_008), decode the archived QOI with the original
C implementation and both valvalia engines. Compare every pixel and check
the companion PNG independently. Encode the same packed pixels with each
implementation and require the exact C stream, including header and end
marker. Check the archived encoding separately since a picture can have
several valid encodings. Repeat both directions on generated RGB and RGBA
images covering all six chunk types, wraparound, collisions and run lengths.
Compare process status, diagnostics and output bytes without normalization.

## A wrong encoder

Change the run limit from 62 to 63. For a row of 63 opaque black pixels
the initial previous pixel is already opaque black. The C encoder emits
`fd c0` (62 then 1). The wrong encoder emits `fe`, which starts an RGB
literal. The byte comparison must fail at offset 14 even if a permissive
decoder happens to recover the original pixels.
