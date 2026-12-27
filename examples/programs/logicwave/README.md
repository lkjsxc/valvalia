# Logic Wave

Simulate a one-bit synchronous circuit and write a scalar VCD waveform to stdout.
Run the [two-bit counter](cases/counter.txt) from the repository root with
`VALVALIA_COMPILER` set to the valvalia executable.

```sh
mkdir -p target
demo=examples/programs/logicwave
"$VALVALIA_COMPILER" run "$demo/main.vva" --engine native \
  --grant input --grant out --grant err --grant status \
  < "$demo/cases/counter.txt" > target/counter.vcd
```

Read `hi lo` as a binary number. The initial value is 00. The six clock
edges produce 01, 10, 10, 10, 11 and 00. The [feedback circuit](cases/feedback.txt)
toggles a register unless `load` selects the external data bit.

## Input

One UTF-8 batch per stdin stream, up to 65,536 bytes. Use one record per
line (LF or CRLF), separate fields with spaces or tabs and omit comments.
Blank lines are ignored. Names match `[A-Za-z_][A-Za-z_0-9]*`, are case
sensitive and have at most 32 bytes. A bit is `0` or `1`.

| Record | Meaning |
| --- | --- |
| `input name` | External bit, initially zero |
| `const name bit` | Fixed bit |
| `and name a b`, `or name a b`, `xor name a b` | Binary gate on wires a and b |
| `not name a` | Invert a |
| `mux name s a b` | Choose a when s is zero and b when s is one |
| `reg name bit next` | Register initialized to bit, sampling wire next |
| `tick bits` | Set all inputs in input declaration order, then clock once |
| `assert name bit` | Check the settled value after the most recent tick |

Declare 1 to 64 distinct wires, including at most 16 registers, before any
ticks. Wires may refer forward. Every referenced wire must exist. Cutting
the edges into registers must leave an acyclic graph. A cycle report gives
a closed path in signal-flow order, starting at the reported declaration.

Supply 0 to 128 ticks. Write the entire vector without spaces, or `-` for
zero inputs. Each tick settles the gates using the new inputs and old register
outputs. All registers sample that snapshot together. Gates settle again
after commit. The model has no delays or unknown values.

## Results

The VCD uses `$timescale 1 ns`, a single `$scope module logicwave`, one
`$var wire 1` per declaration, `$upscope` and `$enddefinitions`. Each directive
ends with `$end`. IDs are `v0`, `v1`, … in declaration order. At `#0`,
`$dumpvars` lists the settled initial values through `$end`. Each following
integer timestamp `#1`, `#2`, … lists only changed post-commit bits in
declaration order, one bit immediately followed by its ID per line.
A timestamp is present even when nothing changes.

The program exits with 0 on success. A failed assertion gives status 1
and the entire waveform. Only the first failure in stream order goes to
stderr. Its trace visits each wire once per phase at most. It follows
both binary operands, the selector and chosen mux input, and each
post-commit register back to its sampled pre-commit input. Pre-commit
register outputs end that branch. Try the [failing batch](cases/trace.txt)
to see the same register in both phases.

Invalid batches give status 2, a diagnostic on stderr and no waveform.
Line numbers start at 1. Line 0 denotes stream errors or the byte limit.

## Checks

Run [check.py](check.py) with Python 3.10 or newer. It reads the same
fixtures, recursively computes each phase with fresh memoization, replaces
the register dictionary simultaneously and expands the emitted changes
to compare every wire. It also checks the first failure trace, cycle
edges, invalid records and inclusive limits.

```sh
python3 -B examples/programs/logicwave/check.py interpreter
python3 -B examples/programs/logicwave/check.py native
```
