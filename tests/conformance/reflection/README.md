Run `valvalia test tests/conformance/reflection --jobs 1 --also-default --inline-limit 64`.
These cases need the library.

A function with a `comptime T: type` parameter is copied once for each type
written at its uses, and a field loop once for each field. Every copy is
ordinary checked code, so the refusals name a copy such as `sum<S>`.

`read.vva` is one packed reader over two records and `names.vva` one header
check over two records. `fields.vva` needs no library. Reproduce its checked
text with `valvalia ir tests/conformance/reflection/fields.vva --no-library`;
`fields_pass.vvair` adds only the runner expectation. `field_type_forged.vvair`
calls the `u8` reader for the `u16` field. `field_place_forged.vvair` stores the
`u16` value in the `u8` field. The checker rejects both although a producer
could claim they came from the same loop.

`plain.vva` and `plain_argument.vva` keep the fields of an ordinary `<T>`
unknown. `missing_trait.vva`, `missing_method.vva` and `assign_type.vva` reach a
field type that the body does not fit. `private.vva` keeps private fields closed
to a loop outside their module.

`lengths.vva` gives one written length a different value in two modules, and
each value has its own copy. `plain_length.vva` refuses an ordinary const
parameter there, because a module constant can have the same name.

`literal_fields.vva` builds records in a literal and `slots.vva` from slots
filled in any order, both without `Default`. `slots_drop.vva` pins the drops of
a missing field, a failing reader and an overwritten slot; rustc 1.97.0 runs the
same program written by hand in the same order. `literal_missing.vva`,
`literal_twice.vva` and `literal_type.vva` reach the ordinary literal rules, and
`slots_moved.vva` reads a slot after its value moved out.
