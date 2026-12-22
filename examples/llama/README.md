# Reading llama2.c files

[`Cursor`](cursor.vva) borrows one byte slice. A read checks the start and
remaining count before adding them. Success advances the cursor and lends
the result from the original bytes. Failure returns a diagnostic and leaves
the position unchanged. `take_at` accepts ordered entries with padding and
rejects any start before the current position. `finish` requires exact EOF.
The checked `window` contract covers the range and returned length.
A [compile-time record](../../docs/language.md#compile-time-records)
groups the four-byte read width with the unsigned bits and signed
dimension type. The two reader signatures project those types. This
makes the wire choice visible in one place but adds more code than
the original two concrete signatures for a single format.

The [checkpoint reader](transformer.vva) walks the tensor layout once before
allocating the model. For each tensor it divides the remaining byte count by
four and the row count before multiplying by the width. Each row count fits
a 64-bit word because it uses at most two positive i32 dimensions. Positions
in this walk are relative to the payload after the 28-byte header. One
`Vec<f32>` owns the decoded words. Its element offsets survive moving the
model and dropping the file. A shared classifier reuses the embedding offset
without reading another tensor. Large valid models still need enough memory
for the weights and the independent KV cache.

The [tokenizer](tokenizer.vva) checks that every signed piece length falls
in `0..=maximum`, where the file header supplies the maximum. Both readers
reject trailing bytes. Version 0 has no magic or file-supplied
offsets. To test those checks the [fixture](fixture/decoder.vva) puts both
files behind a test-only `PAIR` tag and two absolute (start, length) entries.
The application still reads two ordinary files. Run `bash tools/llama-test.sh
target/valvalia` from the repository root.

## Language limits in order of impact

Run `target/valvalia check bench/llama-gaps/NAME.vva --no-store` on each
example. These are small refusals on the compiler at `1fb46bf4`.

1. [Field observations](../../bench/llama-gaps/contract.vva) in
   `#[requires(self.at <= self.bytes.len())]` produce `E_CONTRACT`. The
   specification fragment cannot express the cursor invariant. The reader
   passes a slice and scalar indices to `window` for the bounds contract.
2. [Formatting](../../bench/llama-gaps/fmt.vva) in an inherent method with
   `#[authority()]` reports `E_TRAIT` at `library/fmt.vva` with six applicable
   `fmt` implementations for `usize`. Removing the attribute passes. The cursor
   keeps the empty ceiling and formats diagnostics in free functions.
3. [Nested receiver use](../../bench/llama-gaps/borrow.vva) in
   `r.take(r.remaining())` produces `E_BORROW`. Rust 1.97 accepts it. Binding
   the count before the call works on both compilers.
