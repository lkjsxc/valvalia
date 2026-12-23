# Nine programs

Each file is one complete program. All but `elf` and `explore` use a width supplied by `--grant threads=N`, which never changes the
output.

| Program | What it does | Features it leans on |
| --- | --- | --- |
| [formula](formula.vva) | Parse a formula, differentiate it, find its lowest point | Borrowed tokens and boxed trees, parallel chunks |
| [diff](diff.vva) | Unified diff in linear space (Hirschberg) | A map keyed by borrowed lines, `par` over both passes and both halves, `split_at_mut` |
| [pi](pi.vva) | Digits of pi by binary splitting and Karatsuba | Recursive `par` with owned results, products written into split buffers |
| [tracer](tracer.vva) | Ray tracer with shadows, mirrors and glass, to PPM | A scene of borrowed materials captured by parallel image rows |
| [pack](pack.vva) | LZ block compressor and checked decoder | Compile-time link width and header layout, parallel chunks, `split_at_mut` |
| [elf](elf.vva) | Largest symbols and section totals of an ELF file | Record layouts decoded by field at compile time, symbol names borrowed from the file |
| [concordance](concordance.vva) | Every word of a text with its lines | Maps keyed by borrowed words, returned from recursive `par` |
| [explore](explore.vva) | Run small concurrent algorithms under every schedule, print the shortest failure | Threads as [suspended functions](../../docs/language.md#suspended-functions) whose turns are copied, compared and hashed |
| [trades](trades.vva) | CSV trades summarized by symbol | A record with `&str` fields read by reflection, maps keyed by borrowed cells, recursive `par` with located errors |

```sh
target/valvalia build examples/programs/tracer.vva --grant args --grant out --grant threads=8 -o target/tracer
target/tracer 960 > target/scene.ppm
target/valvalia run examples/programs/diff.vva --grant args --grant files=. --grant out --grant threads=8 -- OLD NEW
```

`bash tools/example-programs-test.sh` compares the interpreter with native code at widths one and four on small inputs,
then compares the two widths on inputs large enough to split. It takes about two minutes.
