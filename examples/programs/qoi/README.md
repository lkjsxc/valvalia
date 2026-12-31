# Quite OK Image (QOI)

This translation of Dominic Szablewski’s C codec shows how valvalia can
encode and decode a picture using borrowed byte slices, a 64-entry pixel
table and explicit wrapping arithmetic without giving the codec any I/O
authority.

The check must reject an encoder that waits for 63 identical pixels to
flush a run. Its byte `fe` would announce an RGB literal. A run of 63
opaque black pixels at the start must instead give `fd c0` (62 and 1).

[codec.vva](codec.vva) translates the in-memory functions from
[qoi.h at ffb2d2c](https://github.com/phoboslab/qoi/blob/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/qoi.h)
under the [MIT licence](LICENSE). Both functions declare `#[authority()]`.
The [entry](main.vva) reads one image from standard input and writes the
result to standard output. Only the entry uses arguments, streams and
exit status. It never opens a path.

## Try it

From the repository root with a [built compiler](../../../README.md#bootstrap-and-use),
encode a row of 63 opaque black RGB pixels and recover it.

```sh
target/valvalia build examples/programs/qoi -o target/qoi-tool
head -c 189 /dev/zero > target/black.rgb
target/qoi-tool encode 63 1 3 0 < target/black.rgb > target/black.qoi
od -An -tx1 -j14 -N2 target/black.qoi
target/qoi-tool decode < target/black.qoi | cmp - target/black.rgb
target/valvalia test examples/programs/qoi --jobs 1
```

`encode WIDTH HEIGHT CHANNELS COLORSPACE` accepts tightly packed rows,
top to bottom, with 3 channels (RGB) or 4 (RGBA, unpremultiplied).
Color space 0 means sRGB with linear alpha and 1 means all channels
linear. `decode` uses the file's channel count. The library also accepts
3 or 4 as an explicit output channel count.

Both functions keep the C bound of `height < 400000000 / width` for
positive dimensions. The command buffers its input and result in memory.
The decoder checks the end marker and rejects truncated chunks, excess
pixels and unfinished images. The C decoder tolerates some of these
files. The comparison below covers valid pictures and bad magic.

## Compare the full pictures

The [external check](check.py) needs Python 3, Pillow and a C compiler
on Linux. Fetch the two pinned inputs into the ignored build directory.
The check verifies both SHA-256 digests before using them.

```sh
mkdir -p target/qoi
curl -fL https://raw.githubusercontent.com/phoboslab/qoi/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/qoi.h -o target/qoi/qoi.h
curl -fL https://qoiformat.org/qoi_test_images.zip -o target/qoi/qoi_test_images.zip
python3 examples/programs/qoi/check.py target/valvalia
```

For each of the eight [official pairs](https://qoiformat.org/), both
engines encode the PNG pixels with the QOI header's channel count and
color space. Every output byte must match a fresh C encoding. Both engines
also decode the archived QOI and must match every channel of the PNG.
The distinction matters for `edgecase`, where the PNG has RGB, the QOI
has RGBA and byte 99 (zero-based) is `35` in the archive and `7b` from C.

The check runs a copy of the encoder with the run limit raised to 63.
It verifies the exact erroneous tag before counting the rejection.
The full run reports 36 checks, including 32 picture comparisons.
