# Module Step

Feed a binary batch to standard input. Each frame has a one-byte tag, a
u32 LEB128 payload length and that many bytes. Tags 0–3 decode one u32,
s32, u64 or s64 respectively and print its decimal value and consumed byte
count. WebAssembly permits padding up to the width limit. A continuation at
that limit is Overlong. Invalid high bits are Overflow. Errors print
`! Reason offset` with a zero-based payload offset (first missing byte for Eof).
Use well-framed batches. Input and output are the only grants.

From the repository root with VALVALIA_COMPILER pointing at valvalia and rustc available,

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/modulestep/check.py interpreter --through 1
nice -n 19 ionice -c 3 python3 -B examples/programs/modulestep/check.py native --through 1
"$VALVALIA_COMPILER" run examples/programs/modulestep/main.vva --engine native --grant input --grant out < target/modulestep/input.bin
```

The driver writes Rust expectations and actual output to target/modulestep.
