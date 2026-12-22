Run `valvalia test tests/conformance/comptime --jobs 1 --also-default --inline-limit 64`.
For a quick isolated check of computed dimensions add `--no-library`.
The cases marked `witness` also run as Rust with a call to `probe()`.

Reproduce the array witness with `valvalia ir tests/conformance/comptime/count.vva --no-library`.
The checked text in `count_pass.vvair` adds the runner expectation. The forged
copy adds a one-element array type and changes only the parameter of `read`
to that type. The caller still supplies two elements. The checker must reject
the call even if the producer claims its length came from constant evaluation.

Run `valvalia ir tests/conformance/comptime/selector.vva --no-library` to
inspect the concrete byte and word arrays. The selector itself has no
runtime function. `selector_field_forged.vvair` adds a rejection expectation
and changes `Links<t17>` field `next` from type 19 to type 21 in that output.
The checker rejects the byte array supplied for the new machine word field.

`fields.vva` uses two unrelated layouts and a concrete
projection loop. Run `valvalia test tests/conformance/pass/worker_packet_layout.vva --jobs 1`
to compare the generated worker protocol to fixed bytes, then
`bash tools/programs-publication-test.sh --compiler target/valvalia` to
exercise real workers after building a compiler containing the new library.

`par_dimensions.vva` sends two computed arrays through parallel calls.
`foreign_sealed.vva` rejects a width request across a module boundary.
Run `bash tools/const-functions-test.sh target/valvalia` to check that
editing a reflected field invalidates the old length and that wide overflow
uses the selected runtime mode during evaluation.
