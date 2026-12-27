Run `valvalia test tests/conformance/deref_coercion --jobs 2 --also-default --inline-limit 64`.

`deref_argument.vva` passes `&Cow<str>`, `&Cow<[u8]>` and references to types with
their own `Deref` where `&str`, `&[u8]` or `&i64` is declared, through one or two
calls; rustc prints the same value. `exclusive_target.vva` does so with `&mut` through
`deref_mut`, and `generic_steps.vva` keeps the steps of a generic definition.
`later_use.vva` and `later_calls.vva` use a named value after a call, loop, match or
closure made it: it keeps its type, and each use makes its own calls in order.
`named_parts.vva` does so for the parts of a named value.
`callable_result.vva` converts the reference that a callable returns. `closure_literals.vva` lets a
call's plain arguments decide its types before the body of a closure literal does.

`nested_row.vva` and `nested_owned.vva` let a borrowed row supply the item type
of a closure. Its call takes `&str` from `&&str` or `&String`. The same call
with `&usize` fails in `reject_nested_row.vva`.

`constructor_targets.vva` and `tuple_parts.vva` convert the operands of constructors and tuples. Another
target, an exclusive target without `DerefMut`, an array behind a call where a slice is
declared and a change to the owner while the view lives stay refused, as in rustc.
