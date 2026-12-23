Run `valvalia test tests/conformance/static_fields --jobs 2 --also-default --inline-limit 64`.

`fields.vva` keeps `&'static str` in records and enum payloads, passes it on
through ordinary functions and reads it back as static text; rustc prints the
same value. The other cases put a shorter view where static text was promised:
in a literal, an argument, an assignment, after a join and through a mutable
borrow. rustc refuses each of them too.
