Run `valvalia test tests/conformance/late_vectors --jobs 2 --also-default --inline-limit 64`.

`late_vec.vva` fills `vec![]`, `Vec::new()` and `Vec::with_capacity(n)` with
references after the binding; rustc prints the same value. A text that ends
before the vector and an element type that nothing fixes stay refused.
