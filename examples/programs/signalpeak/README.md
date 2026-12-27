# Signal Peak

Slide a signed template over unsigned byte readings, one reading at a time.
Each output line gives the signed dot products in start order and the first
zero-based start with the highest score. Only complete windows count.

From the repository root, set `VALVALIA_COMPILER` to the valvalia executable.
For example, with a local compiler, run

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
p=examples/programs/signalpeak
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out < "$p/demo.txt"
```

The [demo](demo.txt) uses a three-point pulse, a negative tie and a template
longer than the signal.

```text
2 8 3 9 2 | -1 2 -1
255 4 4 9 | -128
7 | 1 2
```

```text
[11, -11, 13] | 2
[-32640, -512, -512, -1152] | 1
[] | none
```

In the first row the winning window starts at 2 and scores −3 + 18 − 2 = 13.
In the second row both 4s give −512, so the first one wins.

Supply up to 32 lines per run. Each line has 1–256 readings (0 to 255),
a single `|` and 1–33 weights (−128 to 127). Separate decimal numbers with
ASCII whitespace. A malformed line prints `invalid`. The program reads the
batch to EOF before scoring. Invalid UTF-8 or more than 32 lines produces
only `invalid batch`.

## Check

```sh
python3 examples/programs/signalpeak/check.py interpreter
python3 examples/programs/signalpeak/check.py native
```

The [kernel](kernel.vva) requires equal lengths because the
[dot operation](../../../docs/language.md#dense-slice-operations) uses
the shorter prefix. Two direct calls exercise the
[precondition](../../../docs/language.md#function-specifications).
[Three against three](equal.vva) passes and [three against two](unequal.vva)
must give `E_CONTRACT` at the call. Explicit slice endpoints let the compiler
prove the lengths in the passing case.

The check compares every score and first maximum with Python integer sums
at widths 1, 7, 8, 15, 16, 17, 31, 32 and 33. It also tests malformed
inputs and runs a temporary copy that skips the last pair at width 17.
With 17 zeros then 255 and 16 zero weights then 1, that copy must print
`[0, 0] | 0` in place of `[0, 255] | 1`. A failed build fails the check.
