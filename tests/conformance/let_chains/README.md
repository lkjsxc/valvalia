Run `valvalia test tests/conformance/let_chains --jobs 2 --also-default --inline-limit 64`.

`chains.vva` covers if, else if and while chains, drops on both outcomes and
unlabeled jumps from a chain; rustc (edition 2024) prints the same value.
The others keep `||` after a let, a binding in the else and an unlabeled break
in a written labeled block refused.
