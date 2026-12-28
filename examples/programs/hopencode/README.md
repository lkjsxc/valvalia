# Hop Encode

From the repository root with VALVALIA_COMPILER set to the compiler executable, run

```sh
echo 'operand [r12+r13*4-19]' | "$VALVALIA_COMPILER" run examples/programs/hopencode/main.vva --no-store --engine interpreter --grant input --grant out
python3 -B examples/programs/hopencode/check.py interpreter --through 7
python3 -B examples/programs/hopencode/check.py native --through 7
```

One command per UTF-8 line on stdin. Output goes to stdout. The Rust witness compiles
the same model with a standard input wrapper, so it checks language parity. The
Python expectations are independent. Use Rust 1.98 or later on PATH.

`operand EXPR` prints register width and number, immediate value, label, or
memory width, base, index, scale, displacement and symbol. 16 means absent, 17
means RIP. Use lowercase low-byte, word, dword and qword register names, signed
decimal or hex integers and bracketed addresses. Columns are one-based bytes.

`address EXPR` shows the REX.W and ModRM/SIB/displacement fields for register field zero, without an opcode.

`encode INSTRUCTION` writes hex bytes. Integer operations use 32 or 64 bits,
stack operations use 64, and setcc uses 8. Give a memory size before brackets
when it cannot be inferred. Integer literals keep the named destination width.
Relative integer branch operands are signed displacements from instruction end.

`decode HEX` prints a stream of canonical instructions separated by |. Decoding uses
signed immediates and skips redundant encodings when the text is reassembled.

`asm PROGRAM` takes instructions and standalone labels such as `again:` separated
by |. It prints the number of relaxation rounds including the final stable
pass, then the linked bytes. See [cascade](fixtures/cascade.asm).

`.byte`, `.long` and `.quad` write comma-separated literal values little endian.
`[rip+symbol+4]` measures from instruction end, including immediate fields.

Assembly errors show the one-based line and byte column, error category and full
offending line. Parsing stops at the first invalid statement. Undefined symbols
are diagnosed during linking.
