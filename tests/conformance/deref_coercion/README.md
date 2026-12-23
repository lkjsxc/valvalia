Run `valvalia test tests/conformance/deref_coercion --jobs 2 --also-default --inline-limit 64`.

`deref_argument.vva` passes `&Cow<str>`, `&Cow<[u8]>` and references to types with
their own `Deref` where `&str`, `&[u8]` or `&i64` is declared, through one or two
calls; rustc prints the same value. Another target, an exclusive target, an array
behind a call where a slice is declared and a change to the owner while the view
lives stay refused, as in rustc.
