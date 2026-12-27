# Cue Match

Synchronize two short mono recordings on a shared cue. The [demo](demo.txt)
uses two identical taps on the left and one earlier click on the right.
The first tap wins the tie. The three output frames are
`(1024, 2048)`, `(0, 0)`, `(1024, 0)`.

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary
and run the following command.

```sh
mkdir -p target
p=examples/programs/cuematch
"$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
    --grant files="$p/fixtures" --grant input --grant out --grant err \
    --grant status --grant threads=1 < "$p/demo.txt" > target/cuematch.wav
```

The binary stream on stdout is a stereo PCM WAV. The three records on stderr
for this demo are

```text
left 1 8 0
right 0 16 1
keep 1 4 6
```

Each channel reports its zero-based original peak start, signed score and
number of prepended zeros. `keep` gives the start, exclusive end and total
frame count on the padded timeline before trimming. Here the six aligned
frames shrink to three. Bad input returns status 2 with empty stdout and one
error record on stderr. File errors include the channel, code and zero-based
byte offset. For example, `right pad 63` means byte 63 is missing.

## Inputs and limits

Stdin holds three UTF-8 lines in at most 8,192 bytes. The first two lines are
the left and right relative paths beneath the granted read-only directory.
Spaces within paths are preserved. The third holds 2 to 32 whitespace-separated
decimal integers from −128 through 127, with at least one nonzero weight.

Each regular file is at most 32 KiB including all chunks and padding.
[RIFF decoding](riff.vva) checks the WAVE signature, exact sizes, one
`fmt ` chunk and one `data` chunk. PCM format 1 must specify one channel,
8,000 Hz, 16,000 bytes per second, two bytes per frame and 16 bits per
sample. A format extension must declare its exact extra byte count after
the 16-byte base and two-byte count. Unknown chunks are skipped, including
the required pad byte after an odd payload. At most 8,000 signed little-endian
samples fit the input contract.

The [searches](search.vva) run in `par` on borrowed PCM and shared weights.
File handles stay in the caller. Width one runs in order. Width two permits
concurrent work. Each complete window scores the dot product of the weights
with `min(255, abs(sample as i32) / 128)`. Both earliest maxima must be
positive. The [alignment](align.vva) moves the earlier peak to the later
one, then pads the shorter tail. The [trim](trim.vva) discards only outer
frames where both magnitudes are at most 256. Interior samples keep their
original signs and amplitudes. If every frame qualifies, the output is a
44-byte WAV with no samples. No resampling or audio device is involved.

## Checks and provenance

Quiet Cut (`68c4a0d46`, `examples/programs/quietcut/main.vva`) supplied the
widening rule and the two length placements adapted in the [stereo writer](stereo.vva).
Signal Peak (`bae57deae`, `examples/programs/signalpeak/{kernel,main}.vva`)
supplied the equal-length precondition and strict score comparison. The
precondition prevents a common-prefix dot from silently accepting uneven
slices. Each `Draft` hole has to be filled or abandoned on every normal
return. Ordinary integer placeholders in Rust and C carry no checked
obligation to finish a particular draft. Neither check determines which
samples should coincide.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cuematch/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/cuematch/check.py native
```

[check.py](check.py) builds tap and deterministic noise inputs with Python
`wave` and `struct`, computes scalar scores and indexes both channels by
signed time relative to their peaks. It checks report bytes, every stereo
pair, lengths, entire WAV bytes, errors and the demo at widths one and two.
Each request runs separately so the check sees its own status and streams.

Two scratch edits under `target/` test the boundaries of those guarantees.

* After placing a length, `if stop { hole.give_up(&mut file); return None; }`
  passes. Changing it to `if stop { return None; }` must produce
  `E_OBLIGATION cannot drop hole` at the early return.
* Changing `score > best.score` to `score >= best.score` must run successfully
  and select left frame 3. The right pulse moves from output frame 0 to 2.
  A compile error or trap fails this check.
