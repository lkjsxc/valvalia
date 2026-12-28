# Big Ratio

From the repository root with a valvalia compiler in `VALVALIA_COMPILER`

```sh
printf 'x = 13/7\ndouble(x)\ndecimal 30 x\n' |
  "$VALVALIA_COMPILER" run examples/programs/bigratio/main.vva --engine native --grant input --grant out
nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/check.py interpreter --through 13
nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/check.py native --through 13
```

Input is a batch of UTF-8 lines on stdin. Each nonblank line produces one
line on stdout. The checker writes its deterministic input and Python answers
under `target/bigratio` before comparing the exact bytes. Run one engine at a time.

## Expressions

Write one expression or assignment per line. Assignment prints the result
and updates the variable only after the full expression succeeds. Names
start with an ASCII letter or underscore and may contain digits. Decimal
integer literals and hex literals are exact. The following lines print
13/7, 169/49, 1 and 1.857142 respectively.

    x = (0xA + 3) / 7
    x^2
    floor(x)
    decimal 6 x

Parentheses and calls bind tightest. Exponentiation (caret or double star)
groups to the right and requires an integer exponent. Then come unary signs,
product, exact division, floor division (//) and remainder (%), then addition
and subtraction. Remainder uses the floor quotient. A decimal prefix followed
by a place count changes only the printed representation.
Errors print the kind and zero-based byte
offset in the input line. A lexical error takes priority over parsing.

Calls can appear anywhere in an expression. The following argument names
describe their domains.

| Call | Result |
| --- | --- |
| `double(x)`, `triple(x)`, `abs(x)` | Scale by two or three, or take the absolute value |
| `floor(x)`, `ceil(x)`, `trunc(x)` | Round down, up or toward zero |
| `numerator(x)`, `denominator(x)` | Components after reduction |
| `compare(x,y)` | −1, 0 or 1 |
| `gcd(a,b)`, `lcm(a,b)` | Nonnegative gcd and least common multiple of integers |
| `quot(a,b)`, `rem(a,b)` | Integer quotient truncated toward zero and associated remainder |
| `shl(a,k)`, `shr(a,k)` | Shift a signed integer by an unsigned 32-bit count |
| `invmod(a,m)`, `powmod(a,b,m)` | Inverse and integer power with positive integer modulus |
| `factorial(k)`, `product(j,k)` | Product tree for 1 through k or j through k, inclusive, with u32 bounds |

An empty interval gives one. Noninvertible inputs to invmod and negative
modular powers report `nonunit`. Use powmod for large modular exponents
so each product is reduced immediately.

## Limits

Length and precision use usize. Allocation and recursion use the engine's
heap and stack budgets. The batch, variables and intermediate values must
fit in memory. Extremely large powers, shifts, products and decimal place
counts can exhaust those resources. Time and space limits are independent
of the number of input bytes. Use trusted inputs and a deadline.

## Diagnostic commands

- `:limbs A B` takes two comma-separated lists of base-billion digits,
  least significant first. It prints the sum and absolute difference.
  Limb input accepts values from 0 through 999999999. A malformed limb
  reports its one-based argument number.
- `:text N` reads unsigned decimal or hexadecimal with a 0x or 0X prefix.
  It prints canonical decimal and lowercase hexadecimal, or the zero-based
  byte offset of the first invalid digit.
- `:mul A B` and `:school A B` multiply unsigned decimal or hex numbers.
  The first switches to Karatsuba when both inputs have at least 24 limbs
  and both have nonempty upper halves after splitting at half the longer length.
  The second always multiplies row by row.
- `:divrem A B` prints unsigned quotient and remainder or `zero` for division
  by zero. Multi-limb division uses normalized long division (Algorithm D).

Run `nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/correction.py interpreter`
and repeat with `native` to verify the correction step in a scratch copy.
For B = 500000000000000000000000001 and A = 2B − 1, the two highest
divisor limbs allow an estimate of 2. Only subtracting the full product reveals
the borrow. Disabling add-back must give 2 and a wrapped remainder of 10^27 − 1.

`:int A B K` compares all owned and borrowed operator forms and prints their
sum, difference, product, floor quotient, corresponding remainder, A shifted
left and right by K, truncating quotient, truncating remainder and negated A.
K must fit u32 and the shifted result must fit memory. Right shift rounds
toward negative infinity. Signed zero is always printed as 0.

`:gcd A B` returns G X Y with G nonnegative and A X + B Y = G. The binary
gcd strips factors of two in groups of up to nine. The extended Euclidean
algorithm starts with absolute values and signed coefficients.

`:ratio P/Q R/S K` prints both reduced values, comparison (−1, 0, 1), sum,
difference, product, quotient and the first value truncated toward zero with
K decimal places. Denominators are positive. A denominator of one is omitted.
An undefined quotient prints `zero`, as does an invalid denominator.

`:mod A E M` prints (A+E) mod M, AE mod M, the inverse of A and A raised
to E modulo M. M must be positive. Negative exponents require an inverse.
Missing inverses print `none`. `:power A B E` with nonzero B exercises
the same generic code on integers and fractions. It prints the sum and product
of A and B, then of A/B and B, then A and A/B each raised to E. A negative
exponent on zero in the fraction field prints `zero`.

## Constant series

`:e K` and `:pi K` truncate to K places, from 0 to 4000. The cap keeps
the grouped coefficients and a base 10^18 digit together inside u128.
A working value has two extra blocks (at least 36 guard digits). The
affine steps retain redundant digits, carrying once after the last step.
Each step discards less than one unit in the last place. All slopes
have magnitude at most one, so the errors add to at most the number of
steps in those units before final scaling by the Machin coefficients.

- Sum the reciprocal factorials backwards for e, grouping four terms.
  If F(k) = (1 + F(k+1))/(k+1), the answer is 1 + F(0).
- For pi use 16 atan(1/5) − 4 atan(1/239). For each q evaluate the
  alternating odd-power series S(k) = 1 − (2k+1) S(k+1) / ((2k+3) q²)
  in pairs. Then atan(1/q) = S(0)/q.

The error margin alone does not certify a decimal boundary. For 2000
places the checker compares every digit with stored references, regenerated
in memory using Decimal.exp and Chudnovsky with 55 extra digits. Run
`python3 -B examples/programs/bigratio/constants.py` to rewrite both files.

## Matched timings

From stage 11 the checker also runs `speed.vva` with a monotonic `clock`
grant. To time just those cases run the following one at a time.

```sh
for engine in rust interpreter native; do
  nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/speed.py "$engine"
done
```

The Rust model imports the same five source modules via path attributes.
Set `RUSTC` if rustc is outside PATH and ~/.cargo/bin. Each sample times one
4000 by 4000 decimal digit multiplication, one 4000 by 2000 digit division
and pi to 2000 places in that order. Numbers are seeded and parsed before
timing. Pi includes its decimal formatting. Compare multiple runs on an idle
host before drawing performance conclusions. Python checks all three outputs.
`wide.vva` isolates the paired u128 division and remainder for a grouped
series step with `--grant clock --grant out`. Replace `wide % d` with
`wide - digit * d` to measure quotient reuse.

## Compile controls

Stage 12 requires Rust. `mistakes.py` writes five pairs of shared sources
under `target/bigratio/mistakes`, runs the valid twins on Rust and the
selected engine, and checks the refusal codes for mutable overlap, an
escaping digit iterator, a moved operand, a borrowed local and a narrowing
From conversion. The valvalia checks also require the expected source location.

The default command runs every part through the requested stage. For
separate deadlines on a busy host, run the same command once with each
applicable `--part` value. These are `values` from stage 1, `timings` from
stage 11, `controls` from stage 12 and `threads` for native stage 13.

## Product trees

`:tree 1..=512` computes 512 factorial. The arguments are signed integer
literals or ascending inclusive ranges of u32, separated by commas or
whitespace. An empty product is one. Ranges occupy one entry each. Index
arithmetic uses usize. The parser checks ranges when constructing the
plan. The workers parse individual literals at their leaves. A bad factor
reports its zero-based expanded index. `:serial` uses the same balanced
tree with a single recursive traversal.

Use `--grant threads=2` to permit two workers. With an omitted grant, a
width of one or the interpreter, both arms execute sequentially. Stage 13
adds that grant and checks both commands against Python. The native
checker also runs the `threads` part, which builds two executables and
samples their Linux /proc task directories while each computes 3000
factorial twelve times. Run `python3 -B examples/programs/bigratio/threads.py`
to repeat this probe alone. It requires a host able to start the sibling
and a sampling window long enough to observe it.
