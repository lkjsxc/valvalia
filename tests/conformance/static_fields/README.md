Run `valvalia test tests/conformance/static_fields --jobs 2 --also-default --inline-limit 64`.

`fields.vva` keeps `&'static str` in records and enum payloads, passes it on
through ordinary functions and reads it back as static text; rustc prints the
same value. `projections.vva` and `mixed.vva` select one component through
patterns and calls. `method*.vva` varies the order of two calls to the same
method. `positions.vva` forwards a static input with a borrowed sibling while
`forged.vvair` claims image storage for an input. `map.vva` distinguishes map
keys and values of the same lowered type. `nested.vva` retains the named
record case beside the tuple form. `storage.vva` updates a vector directly
and through a function. `returned.vva` and `short_returned.vva` push through
a mutable reference returned by a helper. The `short_*` cases include later writes, a loop,
an unused definition, a helper, a removed element and exchanged siblings.

`record_field.vva`, `record_field_local.vva`, `record_both_branches.vva` and
`record_or_literal.vva` return a static field through a static record borrow.
`borrowed_record_field.vva`, `text_or_literal.vva` and `record_member.vva`
isolate the field, the text parameter and the borrow of a member.
`reject_local_record.vva` and `reject_record_field.vva` shorten the record
and field lifetimes separately. In `reject_borrowed_type_argument.vva` the
same type argument occurs directly and behind a borrow. The direct slot
cannot discharge the second requirement.

`field_argument.vva` checks the lifetime argument of a nested record at
construction, replacement and return. `field_argument_pair.vva` keeps its
borrowed sibling independent. `field_argument_join.vva` selects between
two mutable borrows returned by a helper. The `reject_field_argument*`
cases cover construction, a helper write, a read-only join, a discarded
annotation and a recursive exchange of lifetimes beside a static literal.
