# Lazy Match

A byte regular expression library with two search engines and a line search
command. It uses an arena of syntax nodes and emits a Thompson program in
reverse order. Program counter 0 accepts. A split orders two continuations,
and a save records a capture boundary. The command grants access to one
read-only directory, command arguments and standard output.

Run from the repository root with VALVALIA_COMPILER pointing at valvalia.

```sh
P=examples/programs/lazymatch
"$VALVALIA_COMPILER" run "$P/main.vva" --engine native \
  --grant args --grant files="$P/fixtures" --grant out -- \
  --dfa -no '[0-9]+' alpha.txt beta.txt
```

Use `--sim` or `--dfa` (default). Combine `-n` for one-based line numbers,
`-v` for nonmatching lines, `-c` for selected line counts and `-o` for
nonempty, nonoverlapping leftmost-longest matches. Count takes precedence
over line or match output. Combining inversion and match output is an error.
Use `--` before a pattern that starts with a dash. Provide at least one
UTF-8 path relative to the grant. With multiple files each record begins
with its path and a colon. A line number, when requested, also ends in a
colon. LF separates lines and output records. A final unterminated line is
searched. CR, if present, belongs to the line. File bytes need no decoding.

## Pattern language

Literal bytes, dot (except LF), inclusive classes such as `[a-f_-]` and
negated classes such as `[^0-9]`, absolute start and end `^` and `$`,
capturing parentheses, alternation, concatenation, `?`, `*`, `+`, `{n}`,
`{n,}` and `{n,m}` are supported. Append `?` to prefer shorter repeats.
Use `(?i)` at the beginning for ASCII case folding. Backslash quotes
one literal byte. Escaped digits are rejected. No backreferences, lookaround
or Unicode character semantics. All offsets are byte offsets, ends exclusive.

The parser accepts up to 512 pattern bytes, nesting depth 48 and repetition
counts up to 255. A conservative expansion bound of 4096 limits even nested
repetitions of empty groups. The command holds at most eight input files at once and buffers all output in memory.

## Library

Use the sibling modules declared by main.vva. Simulation scans ordered
frontiers, retaining the first path to each instruction at each offset.
For captures, forks copy the current register file. Unmatched groups remain
absent. Group zero is the whole match. `find::find_iter` and `capture::captures`
use branch order. Iteration advances one byte after an empty match. Replacement
accepts a template with `$0` through `$9` and `$$`, or a stored callback
with its own captured environment.

`matcher::session` binds an engine's associated state to one program.
Its search reports the earliest start and longest end at that start, even
for lazy repeats. The DFA interns complete sorted epsilon closures. It
memoizes transitions by byte class and final-boundary status. The command
keeps up to 128 states per cache. On overflow all indices become invalid.
The destination is saved by value and reinserted, and the edge into it
is left uncached. Each anchored walk starts at the next candidate offset.
This can take quadratic time, for example on a long repetition of `ab`
with pattern `(ab)*c` and no c.

`error::compile` preserves the parser's byte position through `From` and
`?`. Command failures print one message to stdout instead of partial results.
A pattern error has the form `error OFFSET REASON`. The offset is the
zero-based parser cursor, which can be one past the last offending byte.
See [the diagnostic fixtures](fixtures/errors.tsv).

## Timing

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/lazymatch/speed.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/lazymatch/speed.py native
```

The driver generates 1 MiB of log data, grants the benchmark read access to
that temporary directory and supplies arguments, output and a clock. Each
sample times fresh scratch state plus one leftmost-longest search. Reading,
parsing and compiling are outside the interval. This measures first matches
at offsets 0 to 8192, so it cannot establish full-buffer throughput. Native
figures are medians of seven runs. The interpreter takes one sample. Ratios
divide DFA nanoseconds by simulation nanoseconds. All spans are checked.

For `a+b`, the log contains a run of 288 a's ending in an exclamation mark.
When the first step reaches a state that loops back to itself on the same
byte class, a failed walk can eliminate an entire run of candidate starts.
The optimization stops at a flush, start or end assertion boundary, a change
of column, or a different destination.

## Prefix search

The compiler extracts up to 64 mandatory leading bytes. It appends a
following literal only when the preceding subexpression has a single
complete byte string. Alternation takes the common prefix, counted repeats
contribute their minimum and folding uses ASCII lowercase. The prefix
may produce false positives. Every candidate still runs the automaton at
its absolute offset. A live simulation frontier continues byte by byte,
even if the next prefix occurrence would be further ahead.

The [timing driver](speed.py) compares five spans on both matchers.
On the development host before the prefix search, the failed-run
optimization changed the DFA time for `a+b` from 13.86 s to 1.68 s
on the interpreter, and from 353 µs to 38 µs natively. These are
wall-clock observations on a shared host. Timing is outside the pass
criteria.

With prefix search enabled, the same host found `ERR|ERROR` at byte 8192
in 112 ms by simulation and 125 ms by DFA on the interpreter. Native
medians were 6.5 and 10.9 µs. Before prefix search these were 8.80 s and
3.23 s on the interpreter and 643 and 190 µs natively. Patterns without
a mandatory prefix still take the original search path.

## Borrowing checks

The [ownership fixtures](fixtures/ownership) compile against the same
library sources as the command. Each contains one edit directive.
[The driver](ownership.py) builds both versions in a temporary directory,
checks the fault location, code and reason, and requires the passing
version to print `cat`. The six probes cover a span after dropping its text,
a capture escaping a local vector, an iterator after dropping the program,
mutation while a cached state is borrowed, two parallel arms borrowing one
cache exclusively, and a missing repeat arm in a syntax tree traversal.

`capture::captures_iter` yields a sequence of borrowed group sets. The
table checks that a nested collection of their fields remains usable after
the program drops, provided the text still lives.

## Parallel files

The command reads batches of up to eight files. A recursive `par` splits
the output slots and shares the compiled program, options and input slices.
Every leaf has a separate session. Results are joined in argument order.
The caller holds the directory and output grants throughout. Omit the
thread grant for sequential execution or pass `--grant threads=8` for a
width of up to eight including the caller.

```sh
P=examples/programs/lazymatch
"$VALVALIA_COMPILER" run "$P/main.vva" --engine native \
  --grant args --grant files="$P/fixtures" --grant out --grant threads=8 -- \
  --dfa -c '[0-9]+' alpha.txt beta.txt
```

## Reproduction

Run one engine at a time from the repository root. Set
`VALVALIA_COMPILER` to the absolute path of a prebuilt valvalia with
its embedded library. The development checks used main-14a114495.

```sh
set -e
P=examples/programs/lazymatch
nice -n 19 ionice -c 3 python3 -B "$P/check.py" interpreter --through 14
nice -n 19 ionice -c 3 python3 -B "$P/check.py" native --through 14
```

`--through` accepts stages 1 to 14. The driver emits fresh IR in
`target/`. The main command needs args, out and a read directory. Before
stage 9 the driver grants an empty directory. Only the timing entry needs
a clock. The alias twin uses width two. The last stage tests eight files
and a ninth file in a second batch at widths one and eight with both
matchers, comparing every output byte to Python. The native check also
builds two executables and samples their Linux `/proc/PID/task` counts on
a longer input. More than one task must be observed at width eight.

The [mutation control](mutation.py) compares the same pattern and text
on the original and a scratch copy. It removes the sort and uses only
the first four discovered PCs for identity. On `(a|b)*abbbb` against
`ababbbb`, simulation and the original DFA must accept and the changed
DFA must reject. Compilation failure, timeout or a different discrepancy
fails the control.

The [fixture protocol](table.vva) accepts `--table` followed by one or
more `MODE PATTERN TEXT` triples of single-line ASCII arguments. Each
answer is one line. `bool` and `dfa` return true or false. `span` reports
ordered offsets, `long` and `dfa-long` use leftmost-longest offsets.
A span is written `START-END` or `-` on a miss. `groups` adds pipe-separated
fields including group zero, with `~` for an unmatched group. `find`
lists nonempty matches with a leading pipe per match. `sub=TEMPLATE`
and `wrap=PREFIX` exercise template replacement and a callback that
adds the prefix and a closing bracket. The protocol is for controlled
fixtures and does not escape separators.
