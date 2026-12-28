# Big Ratio

From the repository root with a valvalia compiler in `VALVALIA_COMPILER`

```sh
printf 'limbs 999999999,1 1\ntext 0x2A\n' |
  "$VALVALIA_COMPILER" run examples/programs/bigratio/main.vva --engine native --grant input --grant out
nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/check.py interpreter --through 8
nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/check.py native --through 8
```

Input is a batch of UTF-8 lines on stdin. Each nonblank line produces one
line on stdout. The checker writes its deterministic input and Python answers
under `target/bigratio` before comparing the exact bytes. Run one engine at a time.

- `limbs A B` takes two comma-separated lists of base-billion digits,
  least significant first. It prints the sum and absolute difference.
- `text N` reads unsigned decimal or hexadecimal with a 0x or 0X prefix.
  It prints canonical decimal and lowercase hexadecimal, or the zero-based
  byte offset of the first invalid digit.

The number of limbs is limited by vector length and the available heap.
The program keeps the input batch in memory. Diagnostic limb input assumes
well-formed values in 0 through 999999999.
- `mul A B` and `school A B` multiply unsigned decimal or hex numbers.
  The first switches to Karatsuba when both inputs have at least 24 limbs
  and both have nonempty upper halves after splitting at half the longer length.
  The second always multiplies row by row.
- `divrem A B` prints unsigned quotient and remainder or `zero` for division
  by zero. Multi-limb division uses normalized long division (Algorithm D).

Run `nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/correction.py interpreter`
and repeat with `native` to verify the correction step in a scratch copy.
For B = 500000000000000000000000001 and A = 2B − 1, the two highest
divisor limbs allow an estimate of 2. Only subtracting the full product reveals
the borrow. Disabling add-back must give 2 and a wrapped remainder of 10^27 − 1.

`int A B K` compares all owned and borrowed operator forms and prints their
sum, difference, product, floor quotient, corresponding remainder, A shifted
left and right by K, truncating quotient, truncating remainder and negated A.
K must fit u32 and the shifted result must fit memory. Right shift rounds
toward negative infinity. Signed zero is always printed as 0.

`gcd A B` returns G X Y with G nonnegative and A X + B Y = G. The binary
gcd strips factors of two in groups of up to nine. The extended Euclidean
algorithm starts with absolute values and signed coefficients.

`ratio P/Q R/S K` prints both reduced values, comparison (−1, 0, 1), sum,
difference, product, quotient and the first value truncated toward zero with
K decimal places. Denominators are positive. A denominator of one is omitted.
An undefined quotient prints `zero`, as does an invalid denominator.

`mod A E M` prints (A+E) mod M, AE mod M, the inverse of A and A raised
to E modulo M. M must be positive. Negative exponents require an inverse.
Missing inverses print `none`. `power A B E` with nonzero B exercises
the same generic code on integers and fractions. It prints the sum and product
of A and B, then of A/B and B, then A and A/B each raised to E. A negative
exponent on zero in the fraction field prints `zero`.
