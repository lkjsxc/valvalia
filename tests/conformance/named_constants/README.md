Run `valvalia test tests/conformance/named_constants --jobs 1 --also-default --inline-limit 64`.
These cases need the library.

`positions.vva` uses one constant as an array length, repeat count, const
argument, product factor and call operand. `order.vva` reads constants declared
later, `scopes.vva` reads them through modules, imports and blocks, and
`scalars.vva` calls const functions for each scalar kind. `macros.vva` reaches
the same positions from macro output.

The refusals cover cycles, overflow, a constant of another type, a constant in a
type parameter, an aggregate from a call and a call to an ordinary function.

`lengths.vva` needs no library. `lengths_pass.vvair` is its checked text plus the
runner expectation. `length_forged.vvair` gives the repeat five elements where
the constant says four. The checker rejects it at the call.
