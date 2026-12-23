Run `valvalia test tests/conformance/text_patterns --jobs 2 --also-default --inline-limit 64`.

`callable_text.vva` uses closures and a function as text patterns and counts
their calls; `callable_impl.vva` has an implementation for every callable beside
implementations for other types. rustc prints the same values. The other cases
keep an implementation for `&T` or `Box<T>` beside the callable one, a type that
is not callable and a closure with another result refused, as rustc does.
