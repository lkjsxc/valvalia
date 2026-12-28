# Lower Pass

Lower Pass compiles and runs small integer functions. Each function carries one
input pair. The program prints the source, graph, dominance information, SSA,
optimized forms, live intervals, physical locations and machine code in order.
It executes each form on the same input.

From the repository root with Python 3, Rust 2021 and a prebuilt valvalia compiler
with its embedded library, run

```sh
export VALVALIA_COMPILER=/absolute/path/to/valvalia
p=examples/programs/lowerpass
mkdir -p target
{ echo 10; cat "$p/fixtures/swap.lp"; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
python3 -B "$p/check.py" interpreter --through 8 --mutation
python3 -B "$p/check.py" native --through 8 --mutation
```

## Input

The first line is a decimal stage. The remaining UTF-8 text is one or more
programs separated by a literal `%`. Each program contains one or more functions.
The output ends each program with a line containing `%`. A parse error replaces
that program's output with `error LINE FIELD KIND`. Lines and whitespace-delimited
fields start at one. Blank lines count for locations. Use ASCII whitespace.

```text
fn 2 3
block 0
in 0 0
in 1 1
add 2 0 1
ret 2 0
end
```

Each nonempty line has one operation. A function starts with `fn A B`, contains
blocks numbered from zero in order, and ends with `end`. A block starts with
`block N` and ends with exactly one transfer. A function is independent of
all other functions in the program. All 32 mutable source values start at zero.

| Line | Meaning |
| --- | --- |
| `in D I` | Assign input A or B for I equal to 0 or 1 |
| `lit D N` | Assign signed decimal i32 N |
| `mov D X` | Copy X to D |
| `add D X Y`, `sub D X Y`, `mul D X Y` | Compute with signed 32-bit wrap |
| `div D X Y` | Truncate toward zero, wrap MIN / -1, stop on zero divisor |
| `lt D X Y`, `eq D X Y` | Assign 1 for true, 0 for false |
| `go T` | Jump |
| `br X T F` | Jump to T for nonzero X and F for zero |
| `ret X Y` | Return a pair |

Targets must be defined in the same function and cannot name the entry.
The reader accepts up to 512 blocks per function and 4 MiB of total input.
Use one program per invocation to bound output buffering. Execution allows
10,000 original block entries per function. Added edge blocks cost no fuel.
A run reports a pair, `division-by-zero` or `fuel`. Compiler memory and stack
limits still apply. Large highly connected graphs can expand into many phi
operands and copy blocks. This is a fixture runner for bounded inputs.

## Reading the dump

1. Canonical source with decimal fields.
2. Source outcome.
3. Reachable blocks compacted in source order. Branch edges visit the true
   destination first. Duplicate edges count once. Each node lists successors
   then predecessors. `rpo` lists reverse postorder.
4. `dom B P df ...` gives the immediate dominator and sorted frontier.
   Entry is its own parent.
5. `begin ssa COUNT SIZE` precedes the renamed function. COUNT includes phis
   and excludes transfers. SIZE includes the implicit constant zero at name 0.
   Each `phi D P X ...` selects X on arrival from P. All phis read together.
6. `fold` follows constant folding and copy propagation. Inputs stay symbolic.
7. `common` reuses ordered equal expressions that dominate a use. `dead` removes
   unused definitions. Potentially trapping divisions remain roots.
8. `lower` has edge blocks with scheduled moves. A cycle saves an old value in
   a fresh temporary before overwriting its location.
9. `live V LO HI` gives an inclusive interval in block order. Instructions and
   transfers each occupy one point starting at zero.
10. `allocation S` and `assign V LOCATION` precede the physical program.
    Linear scan can evict the interval ending latest. Registers are r0 through
    r3. Slots s0 through s(S-1) hold spilled values. Four more slots preserve
    registers temporarily borrowed by the emitter. `load R S` and `store S R`
    are the only frame accesses. `test R` sets the nonzero flag, `choose T F`
    branches on it, and loads preserve it. `machine FRAME ORIGINAL` identifies
    the total slot count and the boundary before edge blocks. `output` gives
    the machine result.

The Rust model independently parses and executes source, constructs the graph
and recomputes dominance by deleting each candidate. It replays optimization
counts from the emitted SSA and computes instruction liveness from the lowered
text. Python checks SSA names, dominance of ordinary and edge uses, register
conflicts and machine text execution. The mutation test changes only the
scheduler in a temporary source copy. Sequential moves lose the old first value
in the swap loop, producing `13 13` instead of `13 7`.

## Timing

Stage 11 exercises a reduced dependency chain. Measure the full chain separately
to avoid repeating long timing runs during correctness checks.

```sh
rustc --edition=2021 -O "$p/oracle.rs" -o target/lower-reference
python3 -B "$p/speed.py" rust 20000 target/lower-reference
python3 -B "$p/speed.py" interpreter 20000
python3 -B "$p/speed.py" native 20000
```

The timing entry additionally grants `clock`. Times in nanoseconds cover
parsing through machine execution, excluding stdin, compilation, intermediate
printing and output. The generator emits two inputs followed by dependent
additions. Rust specializes to that single-block, spill-free subset, uses
ordered maps and checks the output. Its timing is a reference for this case
only. Neither runtime is measured with profiling enabled.

## Ownership probes

With `--through 12` the harness also compiles five pairs from `probes/` as
valvalia and Rust. Each negative must fail at the offending line with the
expected ownership diagnostic. Each `_ok` twin must compile and run without
grants. The probes cover rewriting a list while iterating it, arena growth,
two exclusive function borrows, reusing analysis through a moved graph and
a closure reading a dropped table.

In the optimizer itself, the returned use iterator borrows an index of operand
sites. The instruction arena is a separate owner, so the pass can replace its
operands during iteration. It waits until all replacements finish to compact
the arena. A pass changing the index itself can collect its sites first, as
`probes/uses_ok.vva` does.

## Parallel batches

For stage 13, type either `13` or `13 reverse` on the first line. The driver
splits the function arena into disjoint halves. Both workers read the same
settings, optimize their own half and return separate buffers. Reversing
submission leaves the source order of the output intact.

```sh
{ echo '13 reverse'; cat "$p/fixtures/pair.lp" "$p/fixtures/swap.lp"; } |
  "$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
    --grant input --grant out --grant threads=2
```

Without the thread grant, execution is sequential. Width two permits one
worker in addition to the caller. The interpreter supplies the reference
execution. The native stage 13 check uses Linux `/proc` to observe two tasks
during a batch of 256 swaps. Both engine checks compare two orders with
the complete sequential dump, including code and register assignments.

The generic `Pass<T>` trait has an associated `Analysis`. A concrete
`Rewrite` interface lets the sequential driver store heterogeneous passes in
a vector of trait objects. The compiler requires all calls reachable from a
parallel arm to be statically known. The worker calls those same implementations
directly, and each `Rule<F>` keeps its captured closure type.
