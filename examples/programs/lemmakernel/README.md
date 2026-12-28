Run check.py ENGINE --through 1 with VALVALIA_COMPILER set and rustc in PATH. Grant input and out. Send terms on standard input to see shared node identity.
The subst command demonstrates opening and replacing under an existential. #0 is the innermost bound variable.
parse FORMULA checks a canonical round trip. See fixtures/03.in. Columns count bytes from one.
step RULE INDEX... : ARG applies a primitive to zero-based prior successes. See fixtures/04.in for all rules.
The harness compiles tests/*.bad and tests/*.good in the actual crate root with both compilers.
Derived commands mt, double, stable (!!!A to !A), sym and trans expand into primitive steps. reset clears the proof environment.
auto FORMULA repeats intro or split before closing leaves. then FORMULA uses intro then split once. Both display pending goals before reconstruction.
proof NAME opens a script. Write LABEL RULE PREMISES... : ARG on each line, then end. See fixtures/08.in. // starts a whole-line comment.
norm EQ... : LIMIT; TERM rewrites one exact subterm at a time, root first and left to right, using the first matching premise.

## Proof records

Change the opening line to `record NAME` to append a certificate to a
successful script. Feed the certificate alone back to the program to recheck
it. A certificate starts with `replay`, contains consecutive zero-based rows
and ends with `finish N` where N is the number of rows. Each row contains
`INDEX RULE PARENTS... : ARG`, one tab and the claimed sequent. Arguments
have their tabs converted to spaces. Only references to earlier rows are legal.
The final row is the result. A verifier checks each row and the final count.
A different valid proof can also pass. Compare the resulting sequent to the
intended goal when consuming a certificate.

The verifier in replay.vva shares syntax, binding operations and the printer
with the producer. It derives contexts and claims without calling the kernel.
The Python oracle uses its own parser, tuples for trees and de Bruijn indices.
The Rust witness compiles the same rule sources with a standard input adapter.
