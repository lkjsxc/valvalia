# Peg Forge

Peg Forge parses a whole arithmetic expression, configuration value or input
for a named parsing expression grammar. Each command-line argument is a
separate UTF-8 request. Results appear in argument order. Use uppercase for
ordinary recursive descent and lowercase for a memo table private to that
input. A single invocation can mix all three grammars and both modes.

From the project root, point `VALVALIA_COMPILER` at the valvalia executable.

```sh
p=examples/programs/pegforge
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" \
  --engine native --grant args --grant out --grant threads=2 -- \
  'X1+2*3' 'k{app:{name:"a\nb", ports:[80,443]}}' 'rA=Bx|By;B=abc:abcy'
```

The main program needs only arguments and standard output. Without a
thread grant the two halves run sequentially. Width two permits a second
Linux thread in native execution. The interpreter provides the reference
order. No program reads files, the environment or a network socket.

## Requests

- `X` and `x` accept decimal integers, prefix minus, parentheses and the
  left-associative operators `+ - * /`. Multiplication and division bind
  more tightly than addition and subtraction. Literals must fit positive
  i64 or be zero. Every operation checks its signed i64 result, including
  negation and division truncated toward zero. Syntax takes precedence over
  evaluation. Arithmetic errors give the byte offset of the literal or operator
  and either `overflow` or `zero`.
- `K` and `k` accept tables such as `{a:1,b:[]}`, arrays, quoted strings and
  unsigned decimal digit sequences. Tables and arrays use commas without
  trailing commas. Keys start with an ASCII letter or underscore, followed
  by letters, digits or underscores. Keys are case sensitive. Duplicate
  diagnostics identify the second occurrence and the first offset within
  that table. Strings accept UTF-8, the JSON single-character escapes and
  `\uHHHH` escapes, including paired surrogates. Raw control bytes fail.
  The tree uses lowercase hex for decoded bytes. The trailing key index
  lists borrowed key tokens in table completion order and source order
  within each table.
- Both document grammars allow space, tab, LF and CR between tokens.
- `Rspec:input` and `rspec:input` use the first named rule as the entry
  point. `Zspec:input` also shows memo entry count and the numbers of
  reused successes and reused failures. The spec is printable ASCII.
  Separate rules with `;`, for example `A=(A)|x` matches nested pairs of
  literal parentheses around `x`. Capital letters call rules, juxtaposition
  sequences atoms, and `|` tries alternatives in source order. The first
  success commits. Empty alternatives match nothing and succeed. Group
  a compound expression by naming a rule.
- Prefix `&` tests an atom and `!` excludes it. Suffixes `?`, `*`, `+`
  apply to a single atom. A predicate cannot also have a suffix. Star and
  plus refuse a successful iteration with no progress. `$` matches the
  end of the input, `.` one Unicode scalar, and `[a-zA-Z_]` or `[^0-9]`
  one ASCII byte. Inside and outside a class, `\xHH` quotes one ASCII
  byte. Use it for the delimiters `:`, `;`, `|` and for special characters.
  Other characters, including spaces, are literals. For example
  `rA=[a-z][a-z0-9]*$:id7` consumes one identifier.

A node is `tag@start:end` followed by a parenthesized, comma-separated
list of children when present. Ranges are half-open byte offsets into the
input, excluding the command and grammar. Syntax errors show a zero-based
offset, one-based line and byte column, and sorted expectations separated
by `|`. LF starts a line. A failed alternative can contribute a farther
position even when a later alternative succeeds and the enclosing sequence
then fails. Lookahead and ordinary repetition termination keep speculative
errors local. Complete success discards diagnostics.

## Library

[Typed terminals](terminal.vva) implement [Parser](parser.vva) with a
borrowed associated output. [Then](combine.vva) sequences a literal and a
byte class. [Recognizers](peg.vva) combine heterogeneous rules by offset.
[Capture](capture.vva) binds the input lifetime on the method, allowing
one generic call to keep two independent tokens after its parser drops.
`Vab1:ab2` exercises both outputs. `Utext` keeps the first nullable result
after dropping the second input. `Tab` uses the higher-ranked callback
form for a nonempty literal.

Other small probes show prefix matching. `L`, `D`, `E` test literal
`ab`, one digit and end. `S` sequences the first two. `C` chooses
`ab` or `ac`, `F` chooses `ab` or `abc`. `P`, `N`, `B` test nested
lookahead on `ab`, and `H` exercises diagnostic suppression. `?`, `*`,
`+` count matches of `a`, using an empty body for a tail starting with
`~`. Use single-line text for probes that echo tails.

[Batch preparation](batch.vva) interns each distinct grammar and shares
the frozen catalog between workers. Each [session](engine.vva) owns
its immutable source view, node arena, counters and optional [cache](memo.vva).
Use one grammar per session. A cache key is a rule number and byte offset.
Successes reference arena nodes with their recovered diagnostics. Failed
entries retain the failure. Named grammar validation resolves references
and checks cycles through nullable prefixes before parsing. It treats
lookahead as potentially empty, so even an unreachable left cycle can
be refused.

[Request limits](limits.vva) are 8,192 bytes including the command, 512
simultaneous rule calls and 200,000 charged steps, counting rule entries
and named atom attempts. The expanded output tree may contain up to
100,000 nodes. This bounds repeated edges to cached empty nodes.
The host's argument, heap and stack limits still apply. The tree walk and
arithmetic evaluator use an explicit heap stack for long operator chains.

## Check

Use Python 3.10 or newer and Rust 1.97 on Linux with procfs. Run one engine
at a time. The harness writes temporary witnesses under `target/`.

```sh
p=examples/programs/pegforge
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 13
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 13
```

Stages 1–6 exercise terminals through named recursion. Stages 7–10 add
both grammars, diagnostics and memoization. [Python](generate.py) constructs
trees before printing their source, ranges and values. Independent Rust
parsers check [arithmetic](math.rs), [configuration](data.rs) and [named
rules](named.rs). Stage 11 adds a [timed entry](bench.vva) with the
extra `clock` grant. Each sample includes setup, evaluation and rendering,
excluding compilation and output. Single samples can vary with host load.
Stage 12 compares five compiler refusals with passing twins. Stage 13
also checks resource boundaries and width two against sequential Rust.
The native check samples the launched image's Linux tasks, retrying up to
five launches in case the second thread exits before observation.
