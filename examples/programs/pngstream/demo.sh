#!/bin/sh
# From the repository root. Compare packed samples and two deterministic PNGs.
set -eu
: "${VALVALIA_COMPILER:?set VALVALIA_COMPILER to the compiler path}"
p=examples/programs/pngstream
mkdir -p target
work=$(mktemp -d target/pngstream-demo.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" build "$p/main.vva" --no-store \
    --grant args --grant input --grant out --grant errors --grant status \
    --grant threads=2 -o "$work/pngstream"
pngstream() {
    nice -n 19 ionice -c 3 "$work/pngstream" "$@"
}
pngstream inspect 1 < "$p/fixtures/indices.png"
pngstream decode < "$p/fixtures/indices.png" > "$work/samples.rgba"
cmp "$work/samples.rgba" "$p/fixtures/samples.rgba"
pngstream encode rgba 3 3 < "$work/samples.rgba" > "$work/plain.png"
pngstream repack 13 < "$work/plain.png" > "$work/from-raw.png"
pngstream repack 13 < "$p/fixtures/indices.png" > "$work/from-index.png"
cmp "$work/from-raw.png" "$work/from-index.png"
pngstream inspect < "$work/from-index.png"
pngstream decode 3 < "$work/from-index.png" > "$work/recovered.rgba"
cmp "$work/recovered.rgba" "$p/fixtures/samples.rgba"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stream.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    -- 1 < "$work/from-index.png" > "$work/live.rgba"
cmp "$work/live.rgba" "$p/fixtures/samples.rgba"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/stream.vva" --engine native \
    --grant args --grant input --grant out --grant errors --grant status \
    -- crop 120 1 9 8 < "$p/fixtures/wide.png" > "$work/right.gray"
cmp "$work/right.gray" "$p/fixtures/right.gray"
pngstream archive < "$p/fixtures/bundle.bin" > "$work/records.bin"
cmp "$work/records.bin" "$p/fixtures/records.bin"
pngstream compress < "$work/plain.png" > "$work/small.png"
pngstream indexed < "$work/small.png" > "$work/palette.png"
pngstream crop 0 0 3 3 < "$work/palette.png" > "$work/crop.png"
pngstream decode < "$work/crop.png" > "$work/full.rgba"
cmp "$work/full.rgba" "$p/fixtures/samples.rgba"
pngstream adam7 < "$work/plain.png" > "$work/adam.png"
pngstream decode < "$work/adam.png" > "$work/adam.rgba"
cmp "$work/adam.rgba" "$p/fixtures/samples.rgba"
