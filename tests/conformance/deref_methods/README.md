Run `valvalia test tests/conformance/deref_methods --jobs 2 --also-default --inline-limit 64`.

Dot calls through a written `Deref`. rustc prints the same value for every accepted
case and refuses every refused one. `which_deref.vva` counts the calls: a method that
changes the target takes `deref_mut`, any other takes `deref`. `reject_no_deref_mut.vva`
shows that a missing `DerefMut` is an error at the call and not a reason to look further.
`field_read.vva` and `target_write.vva` do the same for fields and for writes through `*w`.
