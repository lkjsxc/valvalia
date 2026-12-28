# Hop Encode

From the repository root with VALVALIA_COMPILER set to the compiler executable, run

```sh
echo 'operand [r12+r13*4-19]' | "$VALVALIA_COMPILER" run examples/programs/hopencode/main.vva --no-store --engine interpreter --grant input --grant out
python3 -B examples/programs/hopencode/check.py interpreter --through 2
python3 -B examples/programs/hopencode/check.py native --through 2
```

One command per UTF-8 line on stdin. Output goes to stdout. The Rust witness compiles
the same model with a standard input wrapper, so it checks language parity. The
Python expectations are independent. Use Rust 1.98 or later on PATH.

`operand EXPR` prints register width and number, immediate value, label, or
memory width, base, index, scale, displacement and symbol. 16 means absent, 17
means RIP. Use lowercase low-byte, word, dword and qword register names, signed
decimal or hex integers and bracketed addresses. Columns are one-based bytes.

`address EXPR` shows the REX.W and ModRM/SIB/displacement fields for register field zero, without an opcode.
