# Kana Convert

This converter reads scripted UTF-8 records. It uses only the dictionary in
each record. IDs count from zero in file order, so two identical entries are
still two choices. The converter compares Unicode scalar values exactly.
It does no normalization, segmentation by grapheme or external lookup.

## Run

From the repository root set `VALVALIA_COMPILER` to the absolute path of
the valvalia executable with its matching library beside it.

```sh
p=examples/programs/kanaconvert
v="$VALVALIA_COMPILER"
"$v" run "$p/main.vva" --no-store --library-dir "${v%/*}/library" \
    --engine interpreter --grant input --grant out < "$p/fixtures/kami.tsv"
rustc --edition=2021 -O "$p/model.rs" -o target/kana-model
target/kana-model < "$p/fixtures/kami.tsv"
for engine in interpreter native; do
    python3 -B "$p/check.py" "$engine" --through 4
    python3 -B "$p/wrong.py" "$engine"
done
```

The two grants are Stdin for the script and Stdout for the answers. The
checker writes input, expected output, Rust output and engine output under
`target/kanaconvert`. Run one check at a time. The mutation test works on a
scratch copy there.

## One request per line

Fields are separated by tabs. LF ends a record and the final LF is optional.
Tabs and LF are reserved. Spaces and CR are ordinary field data. The fields
in order are mode, four transition costs (00, 01, 10, 11), dictionary size,
then four fields per entry (reading, spelling, class, base cost), then the
mode's arguments. Numbers are unsigned decimal. A class is 0 or 1.

| Mode | Arguments | Reply |
| --- | --- | --- |
| D | none | Four costs and every ID with class, base, reading and spelling |
| M | reading | All matches by start then ID, followed by `end` |
| P | reading | Best two paths by bounded full enumeration |
| A | reading | Best two paths from a fresh scan and path table |

A reply ends with a line containing a dot. A malformed record gives
`error KIND FIELD`, with fields counted from one and zero for a whole
record or batch. The `path` line gives total cost, choice count and text.
Each following `word` line gives ID, scalar start and end, byte start and
end, class, word cost, transition cost, reading and spelling. Both ranges
are zero-based and half open. In M there is no preceding word. Literal ID
is dictionary size plus the scalar position, in class zero at cost nine.
Empty input has one path with no choices.

## Why keep two per class?

Compare paths by score, then fewer choices, then the numeric ID sequence.
There are no end charges. Given one end position and class, every future
suffix adds the same fees to all prefixes and preserves that order. A third
prefix in the same class therefore cannot reach the final two. Across
classes the next fee can differ. The table keeps up to four links per row,
sorted globally and pruned within each class. Each link points into the
completed row at its start. Only the first two links in the final row
need reconstructing.

For `かみ` alone, 紙 costs zero and 髪 costs one. Appending `を` adds
four after 紙 and zero after 髪. The very first word changes. The mutation
test discards costlier homophones before extending a path. It must lose
髪を at one and select 紙を at four. Removing 髪 makes both versions
select 紙を at four.

The Rust model searches right to left, keeping two continuations per
preceding class. The Python oracle recursively generates full segmentations,
scores only leaves and sorts them. It covers all 16 subsets of four words,
31 readings of length zero to four and two fee tables.

## Bounds

A batch has at most 2 MiB of input, 8,192 records and 16 MiB of response
data plus a possible final error. Each record has at most 32,768 bytes
before LF. Each dictionary has at most 96 entries with 1–32 reading and
1–64 spelling scalars. The input reading holds at most 256 scalars.
Individual costs stop at 1,000,000. Checked path sums stop at 512,000,000.
P stops after 4,096 attempted extensions. The ordinary table extends at
most four links per match and one literal per position.
