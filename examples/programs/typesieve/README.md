# Type Sieve

Type Sieve checks a small expression language, reports principal types, checks
pattern coverage and evaluates checked expressions. The valvalia program reads
UTF-8 from standard input and writes plain text. It opens no files.

From the repository root, set `VALVALIA_COMPILER` to an absolute path to
`valvalia`. This example prints the two inferred binding types, the expression
type and its value.

```sh
D=examples/programs/typesieve
printf '%s\n' run 'let id x = x in (id 1, id true)' |
  "$VALVALIA_COMPILER" run "$D/main.vva" --no-store --engine native --grant input --grant out
```

```text
1:5 id : (a -> a)
1:8 x : a
(Int, Bool)
= (1, true)
```

## Input

Start each request with its mode on a separate line. The remaining text is
one expression. A line containing only `%%` separates requests. Newlines
elsewhere are whitespace. Locations count lines and UTF-8 bytes from one
within each expression. Use ASCII identifiers and digits. A comment begins
with `#` and continues through the end of the line.

| Mode | Output |
| --- | --- |
| `tree` | Prefix tree with curried functions and applications |
| `resolve` | Each value use and the location it names, or `?` |
| `unify` | Common type and substitution for a pair such as `(Fn(a,b),Fn(Int,a))` |
| `infer` | Principal result type, or a compact diagnostic |
| `bindings` | Each let, function parameter and pattern variable in source order, then the result type |
| `diagnose` | Type or source diagnostics with token markers |
| `value` | Evaluated value or compact diagnostic |
| `run` | Binding report and value, or source diagnostics |

### Expressions

* Use nonnegative integer literals, `true`, `false`, names, parentheses,
  tuples of two or more elements, and lists such as `[]` or `[1, 2]`.
* Function application associates left. From strongest to weakest, the
  operators are application, `*`, `+` and `-`, right-associative `::`,
  then integer `==` and `<`. Arithmetic checks signed 64-bit overflow.
* Write `if p then a else b`, `fun x y -> e` or `let f x y = e in body`.
  A nonrecursive let generalizes its value. A recursive group such as
  `let rec f x = g x and g y = y in f 3` assumes monomorphic function types
  within the group and generalizes at its end. Evaluation is strict.
* Prefix an expression with declarations like
  `type Tree a = Leaf(a) | Join(Tree(a),Tree(a));`. Use uppercase constructors,
  lowercase variables and lowercase type parameters. Fields may refer to
  earlier declarations, the current type, parameters, `Int`, `Bool`,
  `List(t)`, `Tuple(t,u,...)` and `Fn(t,u)`. Supply every constructor field
  at once. Nullary constructors need no parentheses.
* Write `match subject with pattern -> e | pattern -> e end`. Patterns may
  use literals, tuples, lists, cons, constructors, names and `_`. Names
  bind once per arm. A missing example uses `_` for unconstrained fields.
  A redundant arm is an error. Coverage runs after successful inference.

```text
run
type Tree a = Leaf(a) | Join(Tree(a),Tree(a));
let rec sum t =
  match t with
    Leaf(n) -> n
  | Join(x,y) -> sum x + sum y
  end
in sum (Join(Leaf(2),Leaf(5)))
```

## Implementation and limits

The parser stores a tree as an owned vector in child-before-parent order.
Resolution interns source slices and records binder indices. The inference
arena owns disjoint sets and immutable type solutions. Unification takes
two borrowed type terms while compressing paths and lowering levels in the
arena. An occurs check rejects cyclic types. Type letters restart for each
signature. The error printer keeps the programmer's names where available.

The pattern matrix specializes one column at a time. A single integer
column uses a set. Missing examples describe shapes, with one witness per
incomplete outer constructor, or one fresh integer for a literal match. The check treats declared constructor shapes as
possible even for an uninhabited recursive type. Parsing stops at the
first syntax error. Resolution collects unbound uses. Source mode recovers
from independent expression errors with fresh variables, so a broken
expression can trigger further diagnostics.

Closures capture persistent scopes. Recursive scopes store syntax indices to
avoid ownership cycles. A tail transfer replaces the machine's expression and
environment. A unary countdown with a literal exit and stride can keep its
parameter unboxed while still performing every subtraction. Other calls use
the general evaluator. Functions print as `<function>`. Nontermination is
possible. Use an external deadline for unknown programs. Non-tail recursion,
deep syntax, scope destruction and nested pattern products remain subject
to the host stack, heap and time limits. Cons copies the list spine.

## Verification

Run from the repository root with Python 3.10+, rustc in PATH and a writable
`target/`. The harness puts temporary binaries there and uses the selected
compiler with `--no-store`. It checks complete stdout against written answers.
Rust compiles the same modules with a standard-I/O entry, so it checks
language and engine parity. The Python oracle separately implements
substitution and environment scans for the polymorphism cases and enumerates
finite domains for small coverage cases.

```sh
D=examples/programs/typesieve
for engine in interpreter native; do
  python3 -B "$D/check.py" "$engine" --through 13
  python3 -B "$D/mutation.py" "$engine"
done
```

Stage 10 includes the million-step loop. Stage 11 adds a program of 200
sibling chains of 100 nested bindings and a 400-arm match. To time only
those programs run `python3 -B "$D/speed.py" interpreter native`. Each
valvalia timing includes compilation and execution. Rust timings run the
previously built debug witness. Ratios include those different startup costs.
The mutation test builds a temporary copy that generalizes captured
variables and checks the precise wrong result on the unchanged input.

Stage 12 compiles and executes five ownership examples in Rust and the
selected valvalia engine. The harness edits a private copy of each example
to invalidate a borrow or reuse a moved value. It requires a specific
Rust error code and a located valvalia diagnostic for each change.

## Two independent modules

A request starting with `modules`, `modules-reverse` or `modules-serial`
takes exactly two expressions separated by a line containing `%%`.
Each expression has its own scope, type arena and line numbers. The first
two modes submit the pair in opposite orders. Results always appear in
input order. Each module prints either its binding report or its compact
diagnostics. These modes do not evaluate expressions.

```sh
printf '%s\n' modules 'let x = 7 in x' '%%' 'match true with true -> 0 end' |
  "$VALVALIA_COMPILER" run examples/programs/typesieve/main.vva --no-store \
    --engine native --grant input --grant out --grant threads=2
```

With the optional thread grant omitted, execution has width one. The
interpreter checks the reference ordering. Stage 13 compares serial output
and both submission orders to Rust and written answers. The native check
also builds a temporary Linux executable and samples its own child's
`/proc/PID/task` while checking two modules of 6,000 bindings each. It
requires a peak of one thread in the serial path and two in both parallel
paths. This check needs Linux procfs and enough scheduling time to observe
the overlap. The program itself cannot observe the scheduling decision.
