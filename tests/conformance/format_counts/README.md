Run `valvalia test tests/conformance/format_counts --jobs 2 --also-default --inline-limit 64`.

A format width or precision may come from an argument: `{:w$}`, `{:1$}`, `{:.p$}`
and `{:.*}`. rustc prints the same text and refuses the same cases.
