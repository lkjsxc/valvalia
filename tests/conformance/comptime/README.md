Run `valvalia test tests/conformance/comptime --jobs 1 --also-default --inline-limit 64`.
For a quick isolated check of computed dimensions add `--no-library`.
The cases marked `witness` also run as Rust with a call to `probe()`.

Reproduce the array witness with `valvalia ir tests/conformance/comptime/count.vva --no-library`.
The checked text in `count_pass.vvair` adds the runner expectation. The forged
copy adds a one-element array type and changes only the parameter of `read`
to that type. The caller still supplies two elements. The checker must reject
the call even if the producer claims its length came from constant evaluation.
