# Subtitle Cut

Cut and rearrange a UTF-8 subtitle track using an ordered list of source
intervals. The program handles subtitles only. It reads one regular file,
`source.srt`, beneath a read-only directory and reads edits from stdin.

## Demo

Run from the repository root with `VALVALIA_COMPILER` set to the valvalia
executable. The [sample track](demo/source.srt) and [edits](demo/edits.txt)
produce seven cues. The shell saves the subtitles and the provenance records
in separate files.

```sh
mkdir -p target
d=examples/programs/cutsubs
"$VALVALIA_COMPILER" run "$d/main.vva" --engine interpreter \
  --grant files="$d/demo" --grant input --grant out --grant err --grant status \
  < "$d/demo/edits.txt" > target/cutsubs.srt 2> target/cutsubs.map
```

Use `--engine native` for the other engine. The grants supply a
`ReadDirectory`, `Stdin`, `Stdout`, `Stderr` and `ExitStatus` in that order.
Keep the output paths separate from the inputs.

## Input

* The subtitle file may start with a UTF-8 BOM. Both inputs accept LF
  and CRLF, including a final line without a terminator. Bare CR is invalid.
* Each cue starts with a nonempty ASCII decimal label on its own line.
  Leading zeroes, duplicate labels and arbitrary file order are allowed.
  The next line must match `HH:MM:SS,mmm --> HH:MM:SS,mmm` exactly.
  Hours run from 00 to 99, minutes and seconds from 00 to 59. An end
  before the start is invalid. Equal endpoints yield no fragments.
* One or more nonblank payload lines follow. Blank lines separate cues.
  A line containing only Unicode whitespace counts as blank. Leading,
  trailing and repeated blank lines are allowed. Payloads retain all
  other whitespace, punctuation and markup. No tag parsing is performed.
* Each UTF-8 edit line contains three unsigned ASCII decimal integers
  `start end gap` in milliseconds separated by ASCII whitespace. Each
  must fit in a 64-bit unsigned integer and `start < end`. No blank edit
  lines, comments, signs or edit BOM. Either input can be empty.
* The file limit is 1 MiB and 256 cues. The edit limit is 4,096 bytes
  and 32 clips. These byte limits include all line endings and any BOM.

## Timeline and output

Source intervals include the start and exclude the end. For each edit,
advance the output cursor by its gap, place the clip there, then advance
by the entire clip length, including silence. The cursor must stay below
360,000,000 ms (100 hours), even if no subtitles are visible.

Each nonempty overlap produces a separate cue. For example, cue
`[10,30)` with edits `15 25 0` and `15 25 5` yields `[0,10)` and
`[15,25)`. Clips may repeat, overlap and jump backwards. At most
8,192 fragments are possible. Sort by output start, clip position and
original cue position. Stdout contains UTF-8 SRT with LF endings, no
BOM, consecutive numbers from 1 and a blank line after every cue.

On success, stderr contains one space-separated record per output cue.

```text
map output_number clip_position cue_position original_label source_start source_end
```

Positions start at 1. The last two fields give the clipped interval on the
source timeline in milliseconds. The first two demo records are

```text
map 1 1 1 73 20 32
map 2 1 2 003 20 30
```

Input errors leave stdout empty and set status 2. Stderr gives
`error source LINE CODE` or `error edits LINE CODE`. Lines start at 1.
Missing lines use the next expected line. Read errors use line 0 and
append the numeric errno. The codes are `read`, `size`, `encoding`,
`line-ending`, `number`, `timing`, `payload`, `count`, `clip` and
`output-overflow`. Each input is size-checked and decoded before parsing.
Host allocation or stream failures can still trap.

## Verification

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cutsubs/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/cutsubs/check.py native
```

[Parsing](source.vva) groups borrowed lines under each cue. The
[interval index](clips.vva) owns times and ordinals. It narrows the
candidate range using sorted starts and prefix maxima of ends. The
[timestamp functions](time.vva) check the timeline before encoding.

[One traversal](traversal.vva) sends each fragment and its borrowed cue
to the [writer](writer.vva). The [entry](main.vva) also runs that traversal
as a suspended function, checking both byte streams one record at a time.
For nonempty output a separate consumer drops the first continuation.
A drop counter checks that the traversal stopped after exactly one request.

[The check](check.py) marks every active cue at each millisecond in
short clips, coalesces runs within each clip and compares both streams
and exit status. The long timeline has a hand-computed answer. A scratch
copy under `target/` discards repeated cue ordinals. The check requires
that copy to exit successfully with exactly the predicted omission.
