Run `valvalia test tests/conformance/scalar_order --jobs 2 --also-default --inline-limit 64`.

`min`, `max` and `clamp` on a number do not compete with the Iterator methods of
the same name, so they type a closure result. rustc prints the same values.

On a reference they take the reference itself by value: the result and the other
value are references too. A trait's method in the same form ties with them.
