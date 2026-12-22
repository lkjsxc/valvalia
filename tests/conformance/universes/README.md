# Compile-time records

Run `valvalia test tests/conformance/universes --jobs 1 --also-default --inline-limit 64`
with and without `--no-library`. The [boundary](format.vva) returns 511.
The [registry](registry.vva) returns 42 using an inferred record type
and an explicit function type of order one. A [catalog](three.vva)
then requires an inferred registry type to have order two.
The [dimension](dimension.vva)
uses two projections with a symbolic input. The [unused value](all_fields.vva)
must still trap when the caller requests only a type.

Run `valvalia check tests/conformance/universes/alias.vva --no-library`
to see the cycle at the aliased initializer. Compare [direct](direct.vva),
[mutual](mutual.vva) and [function domain](signature_cycle.vva) cycles.
An [unused selector branch](hidden_selector.vva) also obeys the
order-zero boundary.

Regenerate the [forgery](format_forged.vvair) from checked output.
The assignment to `a` now expects a machine word and still receives
the byte selected for 255. The checker must reject it with `E_TYPE`.

```sh
valvalia ir tests/conformance/universes/format.vva --no-library |
    sed '1a# expect: reject E_TYPE
s/local "a" 5 let/local "a" 4 let/' |
    cmp - tests/conformance/universes/format_forged.vvair
```

Run `bash tools/const-functions-test.sh target/valvalia` for the warm
type and value edit, then `bash tools/llama-test.sh target/valvalia`
for the [wire word](../../../examples/llama/cursor.vva) in real reads.
Changing only the record producer from signed to unsigned dimensions
must fail at the dependent transformer and preserve the published image.
