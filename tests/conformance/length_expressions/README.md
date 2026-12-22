Run `valvalia test tests/conformance/length_expressions --jobs 1 --also-default --inline-limit 64`.
These cases need the library.

`positions.vva` and `declarations.vva` write arithmetic as a length in each
position that takes one. `precedence.vva` compares lengths with ordinary `usize`
arithmetic. `symbolic.vva` passes lengths between generic functions while the
parameter is unknown, and `different.vva` keeps `N + 1` apart from `N + 2`.

The other refusals cover underflow, division by zero, a runtime local, a constant
of another type, a call inside an expression and selecting an implementation.

`lengths.vva` needs no library. `lengths_pass.vvair` is its checked text plus the
runner expectation. `length_forged.vvair` drops the added element from the
repeat in `grow`. The checker rejects the returned type.
