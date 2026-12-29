# Interpreter timing on three showcase programs

The input programs are on independent branches. Pin each source tree before
emitting IR so an algorithm change cannot count as an interpreter improvement.
For the December 29 run the baseline was `cfe8a5c943ddfdee1553a053c79067694bc9a4a8`.
Its verified compiler produced the candidate from source with the same library,
`--runtime-source library/runtime.vva --inline-limit 64 --stack-bytes 4294967296`
and `--no-store`. Both ran on the same shared Ryzen 9 9955HX host.

Use a clean worktree with each program commit available, a baseline compiler in
`$A` and the candidate in `$B`. Each compiler has its own matching adjacent
`library`. Prepare the three inputs once.

```sh
mkdir -p target/input
git archive 336ffa244e1de94c586eb3f03e12214fbb7a9881 examples/programs/logmerge | tar xf - -C target
git archive 01ee593d9a4a1b2fb581fa00136fc64c0660a03b examples/programs/rollbackduel | tar xf - -C target
git archive eb0c2c90b5991d52b0e273600c309212fdfd2c27 examples/programs/patchcover | tar xf - -C target
for program in logmerge rollbackduel patchcover; do
    src=main
    if [ "$program" = patchcover ]; then src=bench; fi
    "$A" ir "target/examples/programs/$program/$src.vva" --no-store \
        --library-dir "$(dirname "$A")/library" -o "target/input/$program.vvair"
    for engine in native interpreter; do
        VALVALIA_COMPILER="$B" python3 -B "target/examples/programs/$program/check.py" \
            "$engine" --through 10
    done
done
```

For each IR file use the candidate's `build` command once to obtain the native
output oracle. Run each input with the two compilers in AB, BA, AB order.
Invoke `run FILE --engine interpreter` in a fresh process with input on stdin.
Both commands use `--no-store --library-dir DIR --grant input --grant out`,
switching `input` to `clock` for Patch Cover. Leave the thread count at its
default. Include loading, checking and collecting stdout in each elapsed time.
Sum the three-sample medians across the inputs of each program. The separate
intervals inside Patch Cover overlap that program's elapsed time.

- Log Merge uses the eight cases from `speed.py`'s `workloads(80)` with four
  jobs. Compare the full published rows, counters and peaks with native
  execution and the publication oracle. The stalled K=1 sort here performs
  55,180 comparisons. An earlier program that sorted unconditionally performed
  274,000 comparisons on this input.
- Rollback Duel uses `bench MODE SCHEDULE\n` for all six pairs returned by
  `timings.py`'s `trials()`. Check all output against `expected` and native.
- Patch Cover runs the four series in `bench.vva` once per process with empty
  stdin. Compare all 64 weighted sums with `speed.py`'s `answers()` and native.
  Remove just the final clock measurement from each line before comparing.

## Frame dispatch

Sampling the independent interpreter at 1 ms on the stalled K=1 sort, full
history with immediate delivery and all four Patch Cover series gave 19,024,
6,430 and 10,003 CPU samples. Dispatch took 15.3%, 16.0% and 14.1% self time.
Fetching and cloning instructions took another 5.4%, 5.7% and 4.8% inclusive.
With a borrowed instruction and a frame retained between work boundaries,
dispatch fell to 10.8%, 11.0% and 9.8% self time. These profiles exclude the
CLI. The elapsed times below use the ordinary unprofiled compiler.

| Program | Baseline seconds | Retained frame seconds | Speedup |
| --- | ---: | ---: | ---: |
| Log Merge | 75.577 | 66.026 | 1.145× |
| Rollback Duel | 21.813 | 18.864 | 1.156× |
| Patch Cover | 10.143 | 9.644 | 1.052× |

All 15 process-level medians improved. Patch Cover's shared update interval
fell from 2.226 to 1.963 s, while its shared rebuild interval rose from
1.285 to 1.440 s. Three samples on a shared host give limited precision.
