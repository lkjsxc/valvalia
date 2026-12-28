# Big Ratio

From the repository root with a valvalia compiler in `VALVALIA_COMPILER`

```sh
printf 'limbs 999999999,1 1\ntext 0x2A\n' |
  "$VALVALIA_COMPILER" run examples/programs/bigratio/main.vva --engine native --grant input --grant out
nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/check.py interpreter --through 3
nice -n 19 ionice -c 3 python3 -B examples/programs/bigratio/check.py native --through 3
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
