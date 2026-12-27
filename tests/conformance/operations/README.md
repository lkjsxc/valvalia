Run `valvalia test tests/conformance/operations --jobs 1`. These cases need the
library.

`comptime for op in T.operations()` lists what can be done with a sealed type.
A list that misses a way in would be worse than none, so most cases try to
hide one. Each program compares the whole list with its expected text.

- `hidden.vva` hides the type in structs, enums, tuples, arrays, `Vec`,
  closures, callbacks, `dyn` values, traits, aliases and constants.
- `regions.vva` reaches a private member from a parent module, a sibling
  implementation and a type named by `sealed(U)`.
- `indirect.vva` goes through private traits, function values and
  implementations whose target is an alias.
- `defaults.vva` leaves the type out where a default, a compile-time selector or a
  projection supplies it.
- `derives.vva` and `macros.vva` have members that no reader finds in the
  source by name.
- `constants.vva` lists constants whose own type cannot hold the sealed type.
- `family.vva` separates the instances of a generic type and keeps conversions
  between them.
- `bounds.vva` hands the value to a type the caller picks, through a bound, a
  generic method or an alias, and to instances that hold it. It also pins that
  code opening a listed holder is not repeated.
- `records.vva` lets a value out through slot records and record literals.
- `library.vva` lists a library type that has to be consumed.
- `inside.vva` compares the lists seen from inside and outside the module.

The others are refusals. `../../fixtures/operation-units` repeats the list
across separately checked units.
