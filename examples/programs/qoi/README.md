# Quite OK Image (QOI)

[codec.vva](codec.vva) translates the in-memory encoder and decoder from
Dominic Szablewski’s [qoi.h](https://github.com/phoboslab/qoi/blob/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/qoi.h)
under the [MIT licence](LICENSE). Both functions declare `#[authority()]`.
The [entry](main.vva) reads one image from standard input and writes its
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

The two bytes `fd c0` encode runs of 62 and 1. The [offline cases](cases.vva)
also check the pixel index after a run, wrapping deltas, alpha and bad lengths.

`encode WIDTH HEIGHT CHANNELS COLORSPACE` accepts tightly packed rows,
top to bottom, with 3 channels (RGB) or 4 (RGBA, unpremultiplied).
Color space 0 means sRGB with linear alpha and 1 means all channels
linear. `decode [CHANNELS]` returns packed pixels. Omit the count or use
0 to keep the file’s count. Request 3 to drop alpha or 4 to include it.

Both functions keep the C bound of `height < 400000000 / width` for
positive dimensions. The command buffers its input and result in memory.
The decoder checks the end marker and rejects truncated chunks, excess
pixels and unfinished images. The C decoder tolerates some of these
files. Invalid image data gives status 1, an error on standard error
and no pixels on standard output.

## Compare with C

The [independent answers and wrong encoder](PURPOSE.md) are specified
before the comparison. Use Linux, a C99 compiler, Python 3.9 or later
and Pillow. Start with a fresh directory outside the checkout. The
[fetcher](inputs.py) checks both SHA-256 digests before saving the files.
It also verifies existing copies for offline use.

```sh
export VALVALIA_COMPILER=${VALVALIA_COMPILER:-target/valvalia}
V=$VALVALIA_COMPILER
P=examples/programs/qoi
B=$(mktemp -d)
python3 -B "$P/inputs.py" "$B"
cc -std=c99 -O3 -I"$B" "$P/reference.c" -o "$B/reference"
"$V" check "$P" --no-store
"$V" ir "$P" --no-store -o "$B/qoi.vvair"
"$V" build "$B/qoi.vvair" --no-store --grant args --grant input --grant out \
    --grant errors --grant status -o "$B/native"
python3 -B "$P/check.py" "$B"
```

The [C adapter](reference.c) passes the same bytes to the original
`qoi_encode` and `qoi_decode`. The [check](check.py) compares status,
diagnostics and every output byte, and checks for files left in each
empty working directory. For the eight [official pairs](https://qoiformat.org/),
Pillow supplies independent PNG pixels in the QOI header’s channel count.
The archived `edgecase.qoi` and a fresh C encoding first differ at byte
99 (zero-based), `35` versus `7b`. Both must decode to the same pixels.

The [19 generated inputs](vectors.py) include seeded RGB and RGBA noise
and a stream with every INDEX, DIFF, LUMA and RUN field and both literal
tags. The expected pixels come directly from the channel delta ranges.
The first 64 index reads return transparent black. A second image fills
every slot with a distinct color and reads the slots in order.

Each engine handles 27 encodes, 27 decodes, two alternate encodings, four
channel conversions and eight invalid inputs. The check also runs the
wrong encoder on each engine and requires the exact erroneous tag, for
138 checks in total.

For a matched timing sample, keep the build directory and run

```sh
python3 -B "$P/timing.py" "$B"
```

The [timer](timing.py) encodes and decodes two 16,384-pixel RGBA images,
`edgecase` and `noise-4`. It checks the output of every run. After one
warmup it uses all six orders of C, native and interpreter. It reports
individual times, median and median absolute deviation in milliseconds.
Elapsed time includes process startup, pipes and interpreter IR loading
and checking. Compilation happens before timing.
