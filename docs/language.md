# Language

valvalia has a Rust-shaped surface over independently checked monomorphic IR.
Programs both compilers accept behave the same. [Status](status.md) records gaps;
[IR](ir.md) defines the admission boundary. Executable reference examples live in
[tests/reference](../tests/reference/), with expectations checked by the native gate.

## Scalars and evaluation

| Form | Meaning and lowering | Rejection or rewrite |
| --- | --- | --- |
| Integer literals/types | Unsuffixed literals default to i32 after constraints propagate. Signed/unsigned 8/16/32/64/128-bit types, usize and isize remain distinct. Signed minima, radix and suffix rules apply to patterns too. | An out-of-range literal or conflicting fixed type is E_TYPE; choose a wider type or explicit cast. |
| Integer operators | Checked arithmetic, with the 128-bit source debug-mode policy below; wrapping_add/sub/mul operate modulo the receiver width. Source checked_add/sub/mul/div/rem return Option for all twelve integer types. Checked division and remainder return None for a zero divisor or signed minimum divided by -1. Operands execute once, receiver before argument. | Checked overflow traps R0001. Wrapping/checked methods require matching operand types. |
| Shifts | Ordinary and compound shifts accept independently typed integer counts. Checked shifts validate sign and width before narrowing; release shifts involving a 128-bit operand mask the count as described below. | Invalid checked counts trap R0001. |
| Primitive references | Arithmetic, bitwise and unary operators forward one shared reference to a scalar. | Further indirection requires explicit dereferencing. |
| bool and char | Distinct types; char is a four-byte Unicode scalar, ordered by scalar value. Cast char to integers or u8 to char. A direct unsuffixed integer literal cast to char infers u8. char::from_u32 returns Option. | Surrogates/values above U+10FFFF reject; other integer-to-char casts and character arithmetic reject. Use from_u32. |
| f32 and f64 | Exact decimal rounding selects the written suffix or contextual float type. The fallback is f64. Finite literals include decimal forms with an empty fractional part, such as `1.`. Arithmetic canonicalizes NaNs. Negation flips the sign bit. | Overflowing literals reject. Construct special representations with `from_bits`. |
| Float `from_bits` and `to_bits` | Preserve every bit, including signed zero, signaling state and NaN payloads, through checked `u32`/f32 and `u64`/f64 operations. | Incorrect argument types or counts reject. Numeric conversion uses `as`. |

Expressions execute left to right; logical operators short circuit. Assignment
and primitive compound assignment evaluate RHS before destination/index expressions,
then compound assignment reads the old value. Each operand executes once.
With a borrowed number on the right, as in `total += &part`, the destination and its
index are evaluated first, as Rust does for a trait call
([order](../tests/conformance/compound_borrowed/order.vva), [retargeting](../tests/conformance/compound_borrowed/plan.vva)). The operand
may still read it, as in `x += &(x + 1)`
([case](../tests/conformance/compound_borrowed/reads_destination.vva)), but not keep a
reference to it: `x += &x` is refused. An element of a Vec or the content of a guard is
borrowed exclusively from the start, so `v[0] += &v.len()` is refused too
([case](../tests/conformance/compound_borrowed/reject_owner_read.vva)).
In turn, `*p += &{ p = &mut other; 3 }` writes where `p` pointed before
([case](../tests/conformance/compound_borrowed/retarget.vva)).
`(a, b) = (b, a)` evaluates the right side once, then assigns from left to right.
Tuples, arrays, structs, `_` and `..` nest on the left. `S { x, .. } = value` leaves
the other fields, which drop with the value. A macro may write any part of the left side.
The left side names the value's own shape: `(a, b) = &pair` is E_TYPE where a `let`
would bind references, so write `(a, b) = *&pair`.
[Assignment cases](../tests/conformance/destructuring_assignment/).
A `[T; 0]` binding gives `[]` its element type. An expected `&[T]` or an
explicit `&[] as &[T]` supplies the same context for a borrowed empty array.
Without an element type the binding is rejected. Where `&T` is expected, a
reference to a reference such as `&&T` supplies the inner view at any depth,
also for slices, text and boxed values. The view keeps the original borrow and
cannot outlive its source. `&mut T` needs every layer to be `&mut`.
[Slice and text cases](../tests/conformance/trait_resolution/borrowed_context.vva) ·
[nested references](../tests/conformance/nested_references/).
An unsuffixed number takes the type of the operand beside it, also when that
operand is a method call, as in `0..k.min(n)`. A field of `Self { .. }` or
`Self(..)` gives its type as the written name does. [Cases](../tests/conformance/open_literals/).
A method that only the body in a trait of the program provides types its arguments and result
as a written one does ([case](../tests/conformance/literal_bounds/provided_method.vva)), also where the
call alone gives an argument of the trait ([case](../tests/conformance/trait_resolution/provided_arguments.vva)), and so
does `T::scaled(3)` through the bound of `T` ([case](../tests/conformance/literal_bounds/parameter_call.vva)).
`value.clone()` has the type `T` where a bound of `T` or a supertrait of one declares `Clone` or `Copy`,
so `value.clone() + 2` takes the operand type that `T` declares ([case](../tests/conformance/literal_bounds/declared_clone.vva)). In
`calc(3)` with `fn calc<A: Number>(value: A)` the number takes the one number type that
implements the program's trait `Number`; if several fit, it stays an i32
([cases](../tests/conformance/literal_bounds/)).
A method is looked up while the literal in its receiver is open: with `impl S for W<usize>` alone,
`W(1).score()` calls the method of `S` with a `usize`
([case](../tests/conformance/open_literals/method_receiver.vva)). The receiver form decides first, and two
implementations of one trait [leave the default](../tests/conformance/open_literals/method_receiver_default.vva).
If the receiver may get its type only after the call and that type lacks an operator of the method's bound, the call
[is an error](../tests/conformance/open_literals/reject_late_receiver.vva); a type known at the call
[leads on](../tests/conformance/open_literals/method_known_receiver.vva) to the next method.
A later method is taken only when every earlier one is ruled out, and the default type of a number rules out
nothing. Where another type of the number would have an earlier method, the call
[is an error](../tests/conformance/open_literals/reject_guessed_method.vva) that names it: write `4u16`. This also holds
[behind a `Deref`](../tests/conformance/open_literals/reject_guessed_deref.vva) and before the
[methods of a vector](../tests/conformance/open_literals/reject_guessed_vector.vva). While a number has no type, Rust knows
none of its own methods, so [a trait's method of that name](../tests/conformance/open_literals/reject_guessed_own.vva) is an error here.
So is a call whose number got its type [from a method that is not taken](../tests/conformance/open_literals/reject_guessed_source.vva),
one whose number is [held by a closure](../tests/conformance/open_literals/reject_guessed_closure.vva), and one where an earlier
method asks about [more than three numbers](../tests/conformance/open_literals/reject_guessed_many.vva). An array's
[length from a function](../tests/conformance/open_literals/reject_guessed_length.vva) rules out nothing.
An earlier method that no type of the number has [is passed over](../tests/conformance/open_literals/unfit_candidates.vva)
and types nothing, [whatever else the receiver holds](../tests/conformance/open_literals/settled_receivers.vva), also where one bound leaves the number a single type that
[fails another](../tests/conformance/open_literals/clashing_bounds.vva). Rust stops with an error at some of these calls,
where it does not work out that no type fits. The first method that fits
[types the number](../tests/conformance/open_literals/number_receiver_forms.vva), in the order of the receiver forms.
Valvalia chooses by the type a value has in the end, Rust by what it knows at the call. So a program is accepted
whose number [gets its type later](../tests/conformance/open_literals/late_choice.vva), and Rust may refuse that type.
Inside generic code the one bound that a parameter declares for a trait types the literal:
`V: FromIterator<u64>` makes the items collected into `V` u64
([case](../tests/conformance/open_literals/declared_bound.vva)); two bounds that
[both fit](../tests/conformance/open_literals/reject_two_declared_bounds.vva) decide nothing.
Traps terminate without cleanup or recovery; there is no unwinding.
Cases: [scalar bits](../tests/reference/scalar_bits.vva), [evaluation order](../tests/reference/evaluation_order.vva).

### Overflow at direct calls

A straight-line direct call with exact integer arguments can fail source
checking with `E_OVERFLOW`. The diagnostic locates the call and identifies the
callee operation, its operand values and its result type. Literals, const
items, local copies, integer casts and exact arithmetic can supply those
values. The check follows the selected arm of a comparison guard in an
available scalar body. It covers checked addition, subtraction and
multiplication on integers up to 64 bits.

An unsupported operation clears the caller's known values. The check treats
earlier calls as potentially returning, so it can diagnose a later call even
when an earlier one always traps or diverges. It also checks lowered bodies
of unused functions. Callees with preconditions, loops, further calls or
non-scalar storage are outside the checked fragment.
Independent IR admission and runtime `R0001` apply as before, including to
calls inside caller branches and loops or with unknown arguments.

### Integer arithmetic methods

All twelve integer types expose saturating add/subtract/multiply, overflowing
add/subtract/multiply, checked shifts, Euclidean quotient/remainder and base-two and
base-ten integer logarithms. Overflowing methods return the modular result and
an overflow flag. Checked shifts take a `u32` amount, return `None` at or above
the receiver width, and otherwise retain the receiver's usual shift bits.
Euclidean remainder is nonnegative; zero divisors and the signed minimum with
divisor minus one still trap. Logarithms require a positive value and round down;
`checked_ilog2` and `checked_ilog10` return `None` for zero and negative values.
`checked_neg` returns `None` when the result does not fit, so an unsigned type
negates only zero. `wrapping_neg` is modular, and `wrapping_shl` reduces its
`u32` amount modulo the receiver width.

Signed integers expose `abs`; the signed minimum traps with debug assertions on
and returns itself with them off. `checked_abs` returns `None` for that minimum.
`wrapping_abs` always returns it unchanged; `saturating_abs` and `saturating_neg`
return the maximum for it.
Unsigned integers expose `isqrt` (rounded down),
`is_power_of_two` and `next_power_of_two`. Zero is not a power of two, but its
next power of two is one. A next-power result outside the receiver width traps
with debug assertions on and returns zero with them off;
`checked_next_power_of_two` returns `None` instead. All use ordinary checked
source-library providers. [Edge cases](../tests/conformance/library_slice4/integer_edges.vva)

### Wide integers

`i128` spans -2^127 through 2^127-1; `u128` spans zero through 2^128-1.
Decimal, binary, octal and hexadecimal literals accept the full range, with
underscores, explicit suffixes or a contextual wide type. Unsuffixed literals
still default to `i32` when no constraint selects another type. Signed minima
and literal/range patterns use the complete value, including boundaries that
cross the 64-bit halves. An unrepresentable literal remains `E_TYPE`.
On the current native target both types have size and alignment 16 bytes; ordinary
copies, references, aggregate fields, parameters and returns preserve all bits.

With `--debug-assertions on`, wide `+`, `-`, `*` and signed negation trap on
overflow with `R0001`. With `--debug-assertions off`, these source operations
wrap modulo 2^128. Existing integer arithmetic up to 64 bits stays checked in
both configurations. Division and remainder remain checked in both: a zero
divisor traps `R0002`, and signed minimum divided or reduced by -1 traps `R0001`.
Explicit `wrapping_add/sub/mul` always wrap.

Ordinary and compound shifts infer the integer RHS independently of the left
type. A [count from an iterator](../tests/conformance/operator_traits/shift_count.vva)
keeps its item type, including in destructuring patterns and filter closures.
In debug mode the complete count must be nonnegative and less than the
left width before any narrowing. With debug assertions off, a shift involving
a 128-bit left or right operand masks the count by the left width minus one
before conversion; other shifts retain their checked behavior. Signed right
shift extends the sign bit. Shared scalar-reference forwarding keeps the
existing single-reference rule. These configuration choices are source
lowering: [ordinary IR arithmetic and shifts](ir.md#operations) remain checked.

An enum without fields casts to an integer type, `Level::Low as i32`. The number is the
declared one, with `repr` as its type or isize, then converted like any other integer
([case](../tests/conformance/enum_casts/written_numbers.vva)). The [three values of
Ordering](../tests/conformance/enum_casts/ordering.vva) are `-1i8` for `Less`, `0i8` for
`Equal` and `1i8` for `Greater`. A discriminant may cast a
[sibling variant](../tests/conformance/enum_casts/sibling.vva) by the enum's name or,
in a nongeneric enum, through [`Self`](../tests/conformance/enum_casts/self_variant.vva).
A [free constant](../tests/conformance/enum_casts/reject_free_self.vva) keeps its own
scope. The number can also come through a
[named constant](../tests/conformance/enum_casts/constant.vva).
valvalia also accepts `const X: S = S::B;` with
`enum S { A = 3, B, C = X as isize + 10 }`. Here `C` is 14. Rust 1.101 reports
a layout cycle (E0391) for this enum-valued constant.
valvalia checks explicit discriminants when checking the enum declaration.
A [cycle in their values](../tests/conformance/enum_casts/reject_cycle.vva) gives
`E_CONST_EVAL` even for an [unused enum](../tests/conformance/enum_casts/reject_unused_cycle.vva).
A cast of a known variant depends on that variant's number, including when the
[reference crosses enums](../tests/conformance/enum_casts/cross_enum.vva).
An enum with a field or with a Drop implementation has no such cast
([refusal](../tests/conformance/enum_casts/reject_fields.vva)).

Numeric casts between wide and existing integers preserve the source sign when
widening and keep the low destination bits when narrowing. `bool` and `char`
can cast to either wide type; wide-to-bool and wide-to-char casts are refused.
Wide-to-float conversion rounds once to nearest, ties to even. Float-to-wide
conversion truncates toward zero and saturates to the destination bounds;
NaN becomes zero.

The existing integer providers now include both wide types: `MIN/MAX`,
`checked_add/sub/mul/div/rem`, `saturating_add`, wrapping arithmetic, ordering,
`Default`, decimal `FromStr`, `Hash`, and integer range iteration. `Display`,
`Debug` and the supported binary/octal/hex formatting options preserve the full
value, including the signed minimum. Stable inherent names outside the
implemented providers still receive the located unsupported-member refusal.

[Source controls](../tests/conformance/wide_scalars) and
[direct IR controls](../tests/fixtures/wide_scalars/ir) cover values and
refusals on both engines. The required `tools/wide-scalars-test.sh` also runs
the [unchecked interpreter model](../tests/fixtures/wide_scalars/model/main.vva),
which invokes the independent interpreter without the checker. Rust comparison
remains an optional witness.

### Floats

`f64` is IEEE binary64 and `f32` is IEEE binary32. Both provide the same
checked source surface: primitive constants (`f64::MAX`, `f64::NAN`, ...),
`std::f64::consts` and `std::f32::consts`, byte conversions, classification,
total ordering, adjacent values, sign operations, rounding, correctly rounded
square root and fused multiply-add, integer powers, `to_degrees`/`to_radians`,
`midpoint`, `min`/`max`/`clamp`, and method-call syntax such as `2.0f64.sqrt()`.
Results match Rust bit for bit, except that NaN results are the canonical quiet
NaN. Both widths support `%` and `%=`. The remainder uses a quotient truncated
toward zero and keeps the dividend's sign, including zero. A finite dividend
modulo infinity is unchanged. A zero divisor, infinite dividend or NaN input
gives canonical NaN. [Remainder cases](../tests/conformance/float_text/remainder.vva)

Every libm-style method of Rust's f64 and f32 is checked source: `exp`, `exp2`,
`exp_m1`, `ln`, `ln_1p`, `log`, `log2`, `log10`, `powf`, `hypot`, `cbrt`, `sin`,
`cos`, `sin_cos`, `tan`, `asin`, `acos`, `atan`, `atan2` and the six hyperbolic
functions. Both engines give identical bits. The f32 methods round the f64 result.
Sine and cosine share a fixed-point reduction by π/2 through `f64::MAX`.
Infinite angles and inverse arguments outside [-1, 1] give canonical NaN.
Sine and arcsine preserve signed zero. Both zeros have `log10` of negative
infinity, negative values give NaN and `1.0f64.log10()` is positive zero.

The [accuracy witness](../tools/float-math-witness.sh) compares each result
word on both engines and checks a one-ulp tolerance against the host Rust
math library, two for `log10`, whose shared formula is less exact. For example, `1.0f64.exp()` is 2.7182818284590455, one unit
above `E`. Remainder, zero signs and infinities must match exactly. The
[function witness](../tools/float-functions-witness.sh) measures 23 functions on
each type against 70-digit references and reports how often each equals host Rust.
Over 125,614 results (seeds 11 and 23) every function stays within 1.5 ulp or
within Rust's own largest error on the same inputs. `exp`, `exp2`, `ln`, `log2`,
`powf`, `hypot` and `cbrt` on f64 stay below 0.53 ulp and equal Rust in at least
99.7% of cases. The largest errors are those of Rust's own formulas: `atanh`
near ±1 (9.5 ulp), `tanh` (1.8), `log10` (1.6) and `acosh` (1.5). The f32 methods
stay within 0.5001 ulp except `atanh` (1.6, Rust's formula).
`to_int_unchecked` retains the inherent-member refusal.

Text conversion is exact. `Display` prints the shortest decimal that reads back
to the same value, in fixed notation; `Debug` keeps `.0` on whole numbers and
switches to scientific notation below 1e-4 and from 1e16. A precision such as
`{:.2}` rounds the exact binary value half to even, so `{:.1}` of `0.25` is
`0.2` and of `0.35` (stored as 0.34999...) is `0.3`. Signed zero prints as
`-0`, infinities as `inf` and `-inf`, and NaN as `NaN` without a sign, even
with `+`. Width, fill, alignment, sign and zero padding apply as for integers.
`str::parse::<f64>()` and `::<f32>()` accept Rust's grammar: an optional sign,
then `inf`, `infinity` or `nan` in any case, or decimal digits with an optional
point and `e`/`E` exponent. They round the exact decimal value half to even, so
every Display or Debug output parses back to the same bits. Errors are
`ParseFloatError`, displayed as `cannot parse float from empty string` or
`invalid float literal`. These outputs match Rust 1.97 on randomized bit
patterns, exact halfway decimals and the grammar's edge cases
([float text cases](../tests/conformance/float_text)).

### Single-precision floats

`f32` has IEEE binary32 precision, subnormal values and four-byte storage and
alignment. Decimal literals such as `0.1f32` round once at the chosen precision.
Add, subtract, multiply, divide and remainder keep binary32 results. Remainder
truncates its implicit quotient toward zero and preserves the dividend's zero
sign. Comparisons are unordered for NaN. Explicit numeric casts implement
round-to-nearest ties-to-even for integer-to-float and f64-to-f32 conversions,
and truncation with saturation for float-to-integer conversions.

The library surface and text conversion are described under [Floats](#floats).

`Duration` provides `as_secs_f32`, `try_from_secs_f32`, `from_secs_f32`,
`mul_f32`, `div_f32` and `div_duration_f32`. Converting f32 seconds to a
duration widens exactly, then rounds the fractional seconds to the nearest
nanosecond with ties to even. Scaling widens the f32 factor and uses the
binary64 duration operation to retain finer nanosecond precision.
[Source matrix](../tests/conformance/f32).

### Dense slice operations

[`std::simd`](../library/simd.vva) processes exactly as many elements as
the shortest slice, including the destination. An empty prefix produces
zero for a dot product (positive zero for floats) and no writes. A longer
destination keeps its suffix bit for bit. Shared inputs may overlap each
other. A destination requires an exclusive loan of the whole supplied
slice. It must be disjoint
from every input, even outside the processed prefix. The checker must prove
this separation under the ordinary [loan rules](ir.md#ownership-loans-and-control).

| Function | Operation at index i |
| --- | --- |
| `i32_dot_u8_i8(a, b)` | Sum unsigned byte times signed byte exactly into i32. |
| `i32_dot_i8_i8(a, b)` | Sum signed byte products exactly into i32. |
| `f32_add(dst, x)`, `f32_mul(dst, x)` | Add or multiply x into dst. |
| `f32_scale(dst, scale)` | Multiply dst by the scalar. |
| `f32_axpy(dst, x, scale)` | Round x times scale to binary32, then add to dst and round again. |
| `f32_fma(dst, a, b)` | Round the exact value of a times b plus dst once to binary32. |
| `f32_to_f16(src, dst)` | Store IEEE binary16 bits in u16, rounding to nearest with ties to even. |
| `f32_dot(a, b)`, `f32_dot_f16(a, b)` | Sum rounded products. The latter widens binary16 bits in a before multiplying. |

Each integer dot takes one group of up to 65,536 elements in the common
prefix. A longer prefix traps with R0003 even if all elements are zero.
The [exact sum](ir.md#dense-slice-intrinsics) fits i32 in any order.
Choose group boundaries by slicing. Packing and byte decoding stay in
[ordinary source](../tests/conformance/f32/byte_dots.vva).

Both floating-point dot products use eight binary32 lanes initialized to positive zero.
For each complete group of eight, add product `i` to lane `i % 8`
in input order. Sum adjacent lanes in pairs, then adjacent pair sums,
then the two halves. Add remaining products to this scalar in input order.
Every floating-point dot multiply and add rounds separately to binary32.

All floating-point operations round to nearest with ties to even. Every binary32 NaN
result has bits `0x7fc00000` and every binary16 NaN result has bits
`0x7e00`. The [same cases](../tests/conformance/f32/simd.vva) apply to
the interpreter and both native paths.

Eight lanes fit one AVX2 register. Each block depends on the previous
packed add. Splitting the work among more accumulators can hide add latency
but changes rounding, so a wider implementation must preserve this order.

### Scalar conversion and operator traits

`std::convert::{From<T>, Into<T>}` are ordinary source traits. Identity `From<T>`
and the blanket `Into<U> for T where U: From<T>` retain the exact applied input
type. Every lossless conversion Rust declares between the fixed-width integers,
bool and the floats is available, with `char` to u32/u64/u128 and `u8` to char
([cases](../tests/conformance/library_slice4/conversions.vva)).
`From<f32> for f64` widens exactly for finite values.
For `u128`, `From` accepts bool, char and u8/u16/u32/u64; for `i128`, it
accepts bool, u8/u16/u32/u64 and i8/i16/i32/i64. Identity conversion remains
available. These are exact source-type contracts: usize/isize inputs, signed
inputs to u128, char/u128 inputs to i128, and floating-point inputs do not gain
an implicit `From` implementation. An explicit numeric cast has its separate
truncating/saturating contract.
A unique trait implementation whose receiver is exactly its own type parameter
can supply a conditional method header for a rigid generic receiver, after
written bound methods have been considered. A bound required by one call
does not join the caller’s declared bounds. [The next call](../tests/conformance/closure_values/blanket_calls.vva)
gets fresh equations from its own header. Argument and result context can
then infer the complete applied implementation, as in `value.into()` under
`U: From<T>`, while ordinary selection must still prove every prerequisite.
Concrete receiver implementations cannot supply an undeclared generic
interface, and competing blanket candidates remain unresolved. Trait function
items written without their receiver type, such as `Into::into` in a higher-order
argument, remain a separate located inference boundary.

`TryFrom<T>` and `TryInto<T>` are in the prelude, and every `TryFrom` gives the
matching `try_into`. All pairs of integer types convert: pairs with a lossless
`From` have the error `Infallible`, the others `std::num::TryFromIntError`, whose
text names the direction as in rustc 1.101
([cases](../tests/conformance/library_slice5/integer_try_from.vva)). Rust also
derives an infallible `TryFrom` from every `Into`. That blanket would overlap the
integer implementations here, so a type with only `From` has no `try_into`. Only
[a type into itself](../tests/conformance/method_forms/reflexive_try_from.vva) is
general, and a program [cannot write it again](../tests/conformance/method_forms/reject_reflexive_try_from.vva).
As in Rust, a program cannot write `TryFrom` beside [a `From`](../tests/conformance/library_slice5/reject_try_from_beside_from.vva)
or [an `Into`](../tests/conformance/library_slice5/reject_try_from_beside_into.vva) between the same types, nor for
[`&T` of any T](../tests/conformance/library_slice5/reject_try_from_any_reference.vva).
`char` converts from `u32` and `u8` with `try_from`.

An array `[T; N]` accepts a [vector](../tests/conformance/library_slice5/array_try_from.vva)
of exactly that length by moving its elements in order. A length mismatch gives
the original vector back. Both cases [drop each element once](../tests/conformance/library_slice5/array_try_drop.vva).

For `T: Copy`, converting a [shared slice](../tests/conformance/library_slice5/slice_try_into.vva)
or an [exclusive slice](../tests/conformance/library_slice5/slice_try_from.vva)
to an owned `[T; N]` copies its elements in order if its length equals `N`,
including zero. A different length returns `std::array::TryFromSliceError`.
An [indexed slice](../tests/conformance/library_slice5/indexed_slice_try_into.vva)
can be borrowed implicitly for `try_into()`. The copy uses `std::array::from_fn`
and its temporary vector. Conversion to a borrowed `&[T; N]` is unavailable.

The source operator family in `std::ops` provides these contracts:

| Syntax | Trait | RHS and result |
| --- | --- | --- |
| `+ - * / % \| & ^ << >>` | `Add Sub Mul Div Rem BitOr BitAnd BitXor Shl Shr`, each `<Rhs = Self>` | RHS defaults to the left operand's type. The result is associated `Output`. |
| Unary `- !` | `Neg Not` | Associated `Output`; it need not equal `Self`. |
| `+= -= *= /= %= \|= &= ^= <<= >>=` | Corresponding `*Assign<Rhs = Self>` traits | Exclusive `&mut Self`, an RHS that defaults to `Self`, and a unit result. |

A user type may implement these ordinary traits. For example,
`fn total<T: Add<Output = T>>(left: T, right: T) -> T { left + right }`
uses the exact `Add` implementation selected for `T`.
`impl Mul<f64> for V` makes `v * 2.0` work, and `impl Mul<V> for f64` makes
`2.0 * v` work ([vector case](../tests/conformance/operator_traits/scaled_vector.vva)).
An `impl Add<Meters> for Feet` can coexist with `impl Add for Feet` and
declare its own `Output`. The operands select the application. In
[`-(a + b)`](../tests/conformance/operator_traits/nested_output.vva), the
selected `Add::Output` is the receiver for `Neg`, even when the `Add`
implementation omits its default RHS and returns a different type. When more
than one RHS fits an untyped literal, its default type, i32 or f64, selects it
([case](../tests/conformance/operator_traits/literal_operand_default.vva)).
An implementation whose bound an operand surely fails
[does not count](../tests/conformance/operator_traits/unmet_bound_operand.vva).
It still counts where only this library lacks an implementation that
[Rust may have](../tests/conformance/operator_traits/reject_open_library_type.vva).
An implementation for a [projection](../tests/conformance/operator_traits/projection_implementation.vva)
such as `<u8 as Has>::Part` counts for the type that it names.
A bound of the item that names a parameter comes before the implementations, and
one that names none comes after them; the trait that an `impl` block implements
is no such bound ([cases](../tests/conformance/operator_traits/stated_bound_order.vva)).
The only such bound [fixes the operand](../tests/conformance/operator_traits/reject_only_bound_operand.vva).
An operand that Rust converts, such as `&mut u8` for `Add<&u8>`,
[is converted](../tests/conformance/operator_traits/stated_bound_conversion.vva) before the call.
It also fixes the [open parts of the receiver](../tests/conformance/operator_traits/stated_bound_open_receiver.vva),
and one on a scalar holds for [two scalars](../tests/conformance/operator_traits/reject_scalar_bound_operand.vva) too.
Rust applies it when it reads the operator. A receiver whose type a
[later line](../tests/conformance/operator_traits/reject_later_receiver_part.vva) settles otherwise is refused, and
one that was [not known at all](../tests/conformance/operator_traits/reject_late_receiver_operand.vva) converts no operand.
Bounds that differ [only in a lifetime](../tests/conformance/operator_traits/reject_two_region_bounds.vva) are two.
Where only a lifetime decides whether a bound names a parameter, the operator
[is refused](../tests/conformance/operator_traits/reject_open_region_bound.vva)
unless both readings agree.
Annotate any other untyped operand that several implementations fit.
Generic bodies must establish the canonical library
trait and its exact RHS and output types even when unused. A same-spelled local
trait or inherent method cannot grant the operator. Primitive operations use
the scalar lowering selected above; admitted source operators become ordinary
checked calls. A generic definition's trait recipe survives specialization even if
unrelated type arguments happen to be equal in one instance.

Binary operator calls evaluate their left operand before the right operand.
A [scalar value](../tests/conformance/compound_borrowed/binary_left.vva) is copied then.
A shared reference remains live through the right operand, so `&x + &{ x = 10; 1 }`
is [refused](../tests/conformance/compound_borrowed/reject_binary_left.vva).
An equality or ordering comparison of references borrows the left operand
itself. The right operand may change [a copied scalar](../tests/conformance/compound_borrowed/comparison_left.vva).
It may neither replace [the reference](../tests/conformance/compound_borrowed/reject_equal_path.vva)
nor write [its referent](../tests/conformance/compound_borrowed/reject_less_left.vva).
`String` implements `Add<&str>` and `AddAssign<&str>`. For a known String receiver,
[`s + &t` and `s += &t`](../tests/conformance/library_impls/concat.vva) convert a
borrowed String to `&str`. Neither operation establishes
[an implementation for `&String`](../tests/conformance/library_impls/operand_bound.vva).
A sole implementation for the receiver can supply the reference type for a
[conversion](../tests/conformance/library_impls/operand_coercion.vva). With
[several implementations](../tests/conformance/library_impls/reject_compete_other.vva)
the operand must identify one. An earlier operation in a
[chain](../tests/conformance/library_impls/chained_add.vva) can supply the receiver.
A [later use](../tests/conformance/library_impls/reject_assign_late_convert.vva)
cannot supply it in time for conversion.

Every binary and compound operator may take a borrowed RHS.
Source-trait compound assignment evaluates the destination expression before
the RHS and retains its ordinary exclusive receiver borrow, including when a
generic body later specializes to a primitive type. The independent checker
still verifies the call, moves, borrows, and destruction. Operator query edges
name the canonical trait method at the punctuation token; that token is not an
editable method name. Checked body edits must prove the replacement contract.
Macro-generated operator dependencies retain their expansion origin and
invocation anchor, with the ordinary generated-source edit refusal.

Primitive implementations cover the existing scalar operations: all twelve
integer types support arithmetic, bitwise and assignment contracts; shifts use
`usize` for the existing binary trait and `Self` for assignment. Floating-point
implementations cover addition, subtraction, multiplication, division,
remainder, their assignments and negation.
Boolean implementations cover bitwise operations, their assignments and `Not`.
Integer `Neg` implementations cover the signed types; `Not` covers all integer types.
Each assignment operation requires its own implementation; `Mul<f64>` does not
imply `MulAssign<f64>`.
A shared reference can be `Self`, as in `impl Add for &Number`.
An explicit borrowed RHS can carry its own region, as in
`impl<'left, 'right> Add<&'right Meters> for &'left Feet`. The implementation
can give `Output` the type `&'right Meters`. Both `&a + &b` and `a + &b`
use ordinary calls whose checked return origins govern how long the result
can be used. [Borrowed addition case](../tests/conformance/operator_traits/borrowed_rhs.vva).
Primitive shared-reference forwarding and primitive shift-count widths retain
their scalar semantics. Source coherence reserves all-primitive operator domains
for the library, including primitive aliases, one shared-reference layer and
generic implementations that could overlap them. Unsupported primitive/operator
pairs cannot gain new meanings through user implementations. An explicit nominal
RHS such as `Shl<Count> for u64` remains an ordinary source extension. Public trait
implementations have no independent
private visibility; a private same-spelled provider trait does not implement
the standard operator. Existing coherence rejects overlapping implementations.
Direct, nongeneric nominal receivers remain distinct from primitives even when
they share a name such as i64, in both coherence and concrete selection. Alias,
generic and projected headers retain the
ordinary conservative overlap checks. An implementation for every
`F: FnMut(..)` (or `Fn`, `FnOnce`) may stand beside implementations for scalars,
text, sequences, tuples, structs, enums and references to them, because none of
those can be called. It overlaps one for `&T` or `Box<T>`.
For a trait without arguments, `impl<T: Show> Show for &T` requires `T: Show`.
A program can [implement the trait for a reference to its own type](../tests/conformance/library_impls/reference_format.vva)
when no implementation can cover that type. A possible implementation for the
referent, even one [written later through an alias](../tests/conformance/library_impls/reject_reference_overlap.vva),
keeps the overlap error. Both `format!` and `format_args!` keep a reference
with its own formatting implementation and check each requested trait on it.
Operator traits assert no algebraic laws; see the [future client-law design](operator-laws.md).
Constant blocks retain the existing primitive operand checks even when the RHS
has no definition-wide inferred type. A known nominal RHS still requires its
exact source operator application; generic recipes never become primitive
operations merely because a later instance uses scalar types. Source operator
calls remain outside the supported const-function contract.
[Bit-accumulation case](../tests/conformance/pass/numeric_traits_bits.vva),
[evaluation-order case](../tests/conformance/pass/numeric_traits_compound_order.vva).

## Statements, control and patterns

Functions, structs, enums, constants, aliases, generics, trait implementations,
match, if, while, loop and for are implemented. Assertions, panic and vec forms
are fixed syntax. Literal panic messages and plain named captures of unique immutable outer-block literal bindings become static trap text. Other panic payloads are not evaluated. Write format!(...) bytes through an already granted output capability before panic!().

Blocks accept functions, structs, enums, type aliases, constants, imports, traits
and implementations. Named items are visible throughout their enclosing block
and its descendants. Ordinary module qualifiers still start at the containing
module. A block item can use other visible items and imports. Each item's
generic parameters and runtime bindings belong to that item, so it cannot
capture those of its enclosing function or item. A block implementation takes
part in crate-wide coherence and method selection even in an unreachable block
or an unused function. Named traits still have their lexical scope. A disabled
declaration contributes no name or implementation. Block constants use the
ordinary constant initializer rules in their declaring context. User constants
check even when unused, and library constants follow ordinary library demand.
Source-unit projections retain active block implementations and
their lexical declarations. Static storage remains outside the source subset.

An inherent implementation on a nongeneric struct or enum may declare `const`
members. A value path such as `Ready::EMPTY` selects the member of that exact
nominal declaration and checks its visibility. An import can rename the owning
type, and `Self::EMPTY` works within its inherent implementations. `Self` in the
constant's annotation or constructor denotes the owning type. Initializers admit
scalar literals, string literals, tuples, data constructors and paths to other inherent constants.
A string literal supplies a shared view of immutable program data.
The initializer checks in its declaring module even when unused. Cycles are
rejected. Each use constructs the value with ordinary IR, including inside a
const function. The catalog records value identities such as `value@Ready::EMPTY`.
A nongeneric trait may require a constant with an exact declared type, including
`Self` and its associated types under the exact declaring trait. Each concrete
primitive or nongeneric nominal implementation must supply
that member once, with the same type. A fully qualified value path such as
`<Ready as Flag>::EMPTY` selects the exact receiver and trait; unrelated traits
or receivers with the same member spelling remain distinct. A concrete nominal
type can name a [constant of one visible trait](../tests/conformance/trait_resolution/constant_text.vva)
as `Ready::LABEL`. An inherent member takes precedence. With
[two matching traits](../tests/conformance/trait_resolution/reject_constant_text_ambiguous.vva)
the path must name the trait. Implementation
constants have the trait's member visibility and may not add `pub`. Their inert
initializers use the same ordinary IR and cycle checks as inherent constants,
including paths to other accepted associated constants. No evaluator or IR
operation is added. The catalog exposes `Flag::EMPTY` and
`<Ready as Flag>::EMPTY`, and qualified uses identify the selected implementation
at the authored member token. Renaming these members refuses until a complete
trait-member edit cohort is supported.

Generic code reads a required constant through a type parameter or `Self` with
the qualified form `<A as Alphabet>::BASE`, including in a
[`const fn`](../tests/conformance/trait_resolution/const_function_member.vva).
The definition checks the read against
the declared bound, and each instance uses its implementation's constant through
the same ordinary IR. A [borrowed constant value](../tests/conformance/trait_resolution/bound_constant_text.vva)
retains its static origin. A missing bound or implementation is `E_TRAIT`.
[Cases](../tests/conformance/trait_resolution/).
Trait constant defaults, constants in generic implementations, type-relative
selection such as `A::BASE`, type-alias owners, type-level uses, constant patterns
and calls that require compile-time evaluation remain source boundaries. Existing inherent member and
generic method lookup keeps its own rules.

Free functions and inherent methods may be declared `const fn`. Ordinary runtime
calls use the same concrete functions and checked IR as other calls. Every
const-qualified body is verified, including unused definitions and unreachable
expressions, under its declared generic assumptions. Data constructors, moved
inputs, field access, shared views, matches, scalar operations and local control
flow are supported. Calls must select another declared const function or a data
constructor; a pure implementation of an ordinary method does not make it const.
Implicit destruction must be structurally trivial. Moving a non-Copy or generic
input into the result is allowed; discarding an unconstrained generic input,
heap owner or value with a user destructor is refused. References do not destroy
their referents, and a Copy bound can establish trivial generic destruction.
Trait const methods, generic trait calls, callable/closure invocation, try,
intrinsic calls, allocation, mutable borrowing and mutation through references
remain located limits. Source queries retain const qualification, and checked
renames/body edits preserve it; changing a callee to non-const is rejected when
a const caller depends on it. A module constant or immutable static can call
const functions to compute an integer, `bool`, `char`, `()`, or a tuple or
ordinary non-generic struct made from these types. The checked interpreter returns the
fields in declaration order. The initializer must be allowed to construct
each record in its own scope. Sealed records, values with destructors and
calls to ordinary functions are refused.
[Record initializers](../tests/conformance/named_constants/record_static.vva),
[non-const constructor](../tests/conformance/named_constants/reject_record_static.vva).
[Const-function cases](../tests/conformance/pass/const_function_construct.vva),
[queries and edits](../tools/const-functions-test.sh).

### Computed dimensions

A free `const fn` with `usize` inputs and result can supply an array length,
a repeat count or a braced const argument. For example,

```rust
const fn pad<const K: usize>(n: usize) -> usize { n + K }
fn row<const N: usize>() -> [u8; pad::<1>(N)] { [0u8; pad::<1>(N)] }
fn count<const N: usize>() -> usize { N }
fn example() -> usize { row::<20>().len() + count::<{pad::<1>(20)}>() }
```

Operands are decimal literals, in-scope const parameters and
[named constants](#named-constants-and-length-expressions). A call occupies
the whole dimension. The callee can use ordinary const control flow and call
other const functions. During definition checking, the same resolved function
applied to the same symbolic arguments gives the same dimension. No inverse
is inferred. Computed dimensions cannot select an implementation.

Once operands are concrete the compiler checks the demanded IR closure, then
executes it in the interpreter with no grants or implicit World. Both
stages use the target integer widths and the selected debug-assertion
mode. A runtime arithmetic trap becomes a located compile-time error
when the operation is needed for a dimension. Re-entering
an active scalar call with the same arguments is a cycle. Each evaluation has
a compiler work limit of 65,536 interpreter steps and 256 active calls.
The compiler follows [dimension dependencies](../tests/fixtures/const_dependencies.vva)
until the chain ends or a function recurs in the same chain. Each evaluation
allows 256 function instances. Cycles, exhausted budgets and arithmetic traps
report `E_CONST_EVAL` at the application.
Const bodies participate in the frontend layout fingerprint, so even a
same-width edit to a transitive helper forces fresh elaboration.
[Examples and refusals](../tests/conformance/comptime/)

### Named constants and length expressions

A `usize` module or block constant works wherever a compile-time number does:
as an array length, repeat count, const argument, or operand of a product or
dimension call. Its initializer may use arithmetic, other constants in any
order and const calls. The same places take arithmetic directly. The compiler
follows the [nested operands](../tests/conformance/source_depth/) of array
lengths and repeat counts without a separate nesting limit.

```rust
const WIDTH: usize = 1 << 4;
const fn twice(n: usize) -> usize { n * 2 }
const HEIGHT: usize = twice(WIDTH) + 1;
struct Row<const N: usize> { cells: [u8; N] }
fn image() -> [u8; WIDTH * HEIGHT] { [0u8; WIDTH * HEIGHT] }
fn row() -> Row<{HEIGHT + 1}> { Row::<{HEIGHT + 1}> { cells: [0u8; HEIGHT + 1] } }
fn grow<const N: usize>(cells: [u8; N]) -> [u8; N + 1] { [cells[0]; N + 1] }
```

A single name needs no braces as a const argument. An expression does. The
operators are `+ - * / % << >> & | ^` and parentheses, with their usual
precedence. A length containing both a call and an operator refuses: put the
whole expression in a const fn.

Every value comes from the interpreter used for [computed
dimensions](#computed-dimensions), under the same limits. Overflow, division by
zero and a cycle refuse with `E_CONST_EVAL`; an unrepresentable product keeps
`E_CONST_OVERFLOW`. A constant of another type refuses with `E_TYPE`. The checked
IR holds only the resulting number.

While a parameter is unknown, two lengths are equal when their operations and
operands are equal. `N + 1` and `1 + N` are therefore different, although
products may be reordered. An implementation cannot be selected by an
expression. Queries and checked renames follow each constant and parameter
inside an expression.
[Constants](../tests/conformance/named_constants/),
[expressions](../tests/conformance/length_expressions/)

### Compile-time types

A free `const fn` returning `type` selects a named runtime type. Its tail
can be a name or an `if` expression with a type in each branch. Conditions
use ordinary const semantics. Each choice resolves in its declaration scope,
including choices in unused branches. The inputs are `usize` operands.
A call in a type position is resolved once its inputs are known.

```rust
const fn index(n: usize) -> type { if n <= 255 { u8 } else { usize } }
struct Links<const N: usize> { next: [index(N); N] }
```

The [boundary program](../tests/conformance/comptime/selector.vva) stores a
255 sentinel in a byte and a 256 sentinel in a machine word. Its sum is 511.
A selector cannot be a runtime function or a source of integer tags.
`type` classifies runtime types only. It cannot classify itself, even through
an alias. A [compile-time record](#compile-time-records) can carry that
choice alongside values and higher-order types.

### Finite families

A free `const fn` can describe a result across a finite set of possible
worlds. Each world is a number. Its meaning comes from the program.
For instance, two instruments started in the first six milliseconds.
A common flash links their clocks. The second instrument samples every
two milliseconds.

```rust
const fn fits(w: usize) -> bool { w / 6 + 4 == w % 6 + 2 }
const fn tick(channel: usize, index: usize) -> type across w in 0..36 if channel < 2 && fits(w) {
    if channel == 0 { w / 6 + index } else { w % 6 + 2 * index }
}
```

In the [running example](../examples/synchronise.vva), `tick(0, 8)`
and `tick(1, 3)` name the same type. Their common time can be 8, 9, 10 or
11. A function taking `Volts<At>` and `Amps<At>` accepts this pair.
Changing the current index to 2 gives a different type.

The optional `if` guard admits worlds. Each application needs at least one
admitted world. There are three ways to use the rows.

| Declaration after the inputs | Body | Result |
| --- | --- | --- |
| `-> type across w in 0..N` | `usize` | An anonymous type identified by the resolved declaration and all admitted `(w, value)` pairs |
| `-> usize across w in 0..N` | `usize` | The common value, if all admitted worlds agree |
| `-> usize across w in 0..N choose i in 0..M` | `bool` | The least single `i` that works in every admitted world |

A guard goes before `choose`. It can read the inputs and `w`. Only the
body can read the candidate `i`. Each candidate is checked in every
admitted world, even after finding a solution. An excluded world skips
the body. A trap is an error, including in the guard.

The [album](../tests/conformance/across/album.vva) covers four slots
with five items. Both reconstructions have a spare. Their removable
indices are {1, 2} and {0, 4}. The compiler can supply the coverage
to `Display<4>`. The book carries its possible origins as a const
parameter. A call to `book.sell()` fails on `Book<3>`. After a right
margin rules out origin zero, the same method on `Book<2>` removes
item 1 and preserves the other four.

Use a nongeneric declaration with simple `usize` parameters. Calls take
[computed dimension operands](#computed-dimensions), including a caller's
const parameters. During definition checking,
[repeating the same symbolic input](../tests/conformance/across/symbolic.vva)
preserves the type. [Two independent parameters](../tests/conformance/across/symbolic_mismatch.vva)
cannot promise the same type just because one call has matching columns.
Use a type result in a type position, and a numeric result in a dimension
or ordinary expression. These declarations have no runtime entry.
Write a tail expression. An explicit `return` cannot leave a family.
Helpers have ordinary const semantics.

Ranges are half open, starting at zero, with positive decimal literal
bounds. The compiler accepts up to 4,096 world and candidate pairs per
application, counting one candidate without `choose`. The ordinary
[constant evaluation limits](#computed-dimensions) apply to each pair.
An empty domain gives `E_WORLD_EMPTY`, disagreement gives `E_WORLD`,
and no uniform choice gives `E_WORLD_CHOICE`. The model is a premise
supplied by the program. Every conclusion is relative to that model.

### Field reflection

A free function can take `comptime T: type`. A field loop then visits the
fields of `T` in declaration order. The body sees one field at a time:

| Form | Meaning |
|---|---|
| `f.name` | the field name as a string literal |
| `f.ty` | the field type, as in `let x: f.ty` or `f.ty::read(..)` |
| `f.width` | packed bytes of a builtin `u8`, `u16`, `u32`, `u64` or `usize` |
| `value.(f)` | the field itself, for reading, borrowing or assignment |

```rust
fn read<comptime T: type>(bytes: &[u8]) -> T {
    let mut out = T::default();
    let mut at = 0usize;
    comptime for f in T.fields() {
        out.(f) = f.ty::read(&bytes[at..at + f.width]);
        at += f.width;
    }
    out
}
let header = read::<Header>(&file);
```

A record literal takes a field loop too, so building a record needs neither
`Default` nor a count of its fields:

```rust
fn read<comptime T: type>(b: &[u8], at: &mut usize) -> Option<T> {
    Some(T { comptime for f in T.fields() { f: f.ty::read(b, at)? } })
}
```

The loop writes `f: value` for its own field and nothing else. The copies are
ordinary field values in declaration order, so the rules of a record literal
hold: each field exactly once, and no record before the last value exists. When
a value leaves early through `?` or `return`, the values already built drop in
reverse order. Named fields may stand beside the loop.

When fields arrive in another order, `comptime T.map_fields(|f| value)` makes a
record with one slot for each field. A slot has the field's name and the type of
its own value:

```rust
let mut slots = comptime T.map_fields(|f| None::<f.ty>);
comptime for f in T.fields() {
    if name == f.name { slots.(f) = Some(f.ty::parse(text)?); }
}
Some(T { comptime for f in T.fields() { f: slots.(f)? } })
```

A `const fn` may take the type as its first argument instead, which suits an
array length:

```rust
const fn packed(comptime T: type) -> usize {
    let mut n = 0usize;
    comptime for f in T.fields() { n += f.width; }
    n
}
fn bytes() -> [u8; packed(Header)] { [0u8; 5] }
```

Every use writes the type, because a template has no meaning without it. The
ordinary type and constant arguments beside it can be left to inference. The
compiler copies the function once for each type and the loop body once for each
field, in the template's own scope. Each copy is checked as ordinary source and
a diagnostic names the copy, such as `read<Header>`. A field whose type lacks
the trait that the body calls is refused at that call. A template that nothing
uses is only parsed.

An ordinary `<T>` keeps its fields unknown. So does a private field when the
loop stands outside the fields' scope, as for a
[foreign sealed record](../tests/conformance/comptime/foreign_sealed.vva).
Only structs have fields to visit. A loop can also name a concrete record, as in
`Header.fields()`, and loops nest under distinct names. `break` and `continue`
cannot leave a field loop, whose copies are not iterations, even by naming an
outer label; `return` can leave the function. Methods cannot take compile-time types yet. One program is limited
to 4,096 copied functions and 1,048,576 copied expressions. The full type
argument participates in the identity of each instance.

The [worker protocol](../library/workers.vva) uses these operations to encode
and decode little-endian fields without padding, and an
[independent byte fixture](../tests/conformance/pass/worker_packet_layout.vva)
pins its bytes. [Reflection cases and forgeries](../tests/conformance/reflection/).

### Operations of a sealed type

An operation loop visits what code outside a [sealed type](#sealed-structs-and-enums)
can do with it:

```rust
fn surface<comptime T: type>() -> String {
    let mut text = String::new();
    comptime for op in T.operations() {
        text.push_str(op.signature);
        text.push_str("\n");
    }
    text
}
```

| Form | Meaning |
|---|---|
| `op.name` | the name of the function or constant |
| `op.signature` | its full path, parameters and result as text |
| `op.ty` | its result type, or the type of the constant |
| `op.params()` | in a nested `comptime for p in op.params()`, each parameter as `p.name` and `p.ty` |

Only a sealed or linear type can be listed. Any code that sees the fields of
another type can change it without calling anything, so the loop refuses it.

The list holds more than methods. A free function of the module can forward to
a private method, so it counts as well. The loop visits:

- every member of the type that the loop can name, and every trait
  implementation for it, even of a private trait;
- the members that `derive` writes. `Copy` is listed because it gives a second
  value;
- every function, constant and default trait method that sees a private member
  of the type, or a private function that handles it, and whose declaration can
  hold, lend or hand over a value of it.
  That includes a value inside another struct, enum, tuple, array, `Vec`,
  closure, `dyn` value or returned `impl Trait`, and a callback or a trait that
  receives one, also through a generic method;
- for `sealed(U)`, the members of `U` whose declaration can do the same;
- every function with a compile-time type parameter that sees such a private
  member or function.

For one instance of a generic type, such as `V<bool>`, members of `V<u64>` stay
out unless one can hold the other or their declaration names more than `Self`, as
a conversion between the two does.

A declaration the compiler cannot judge is listed. The list can therefore name
something harmless, or something the loop's own code cannot call.

Four things stay outside the list. Moving, dropping, swapping or forgetting a
whole value needs no operation. A function that makes a value and keeps it to
itself has nothing of the type in its declaration. A function that accepts
every type, such as `fn same<X>(x: X) -> X`, can only do what the listed
operations do. Code that only combines listed operations, in the client or
another module, is not repeated.

**A holder counts as its contents.** When a listed operation hands out a
struct, enum or collection with a value inside, code elsewhere that takes the
value out of that holder is not listed, even if the client could not open the
holder itself. Read such an entry as giving away the value.

An operation loop is a statement. A record literal and `map_fields` visit fields
only, but the value they give a field can contain an operation loop.

The loop sees the program it is compiled with. It also depends on where it
stands: inside the module it visits the private members too.
[Cases](../tests/conformance/operations/) and a
[test that pins a public surface](../examples/surface.vva).

### Compile-time records

A module-level `comptime struct` groups type choices with `usize` values.
A free, nongeneric `const fn` with `usize` inputs constructs one such record
at the end of each branch. Initializers name each field once. A type
initializer is a named type in the constructor's scope. Value initializers
follow ordinary const rules. Project a call's field where a type, a value
or an array length is required. Type and length projections can take
literals or const parameters. A value projection in a function body
needs concrete arguments when the body is checked. All fields of
the selected constructor are evaluated in
declaration order, even when the caller reads only one.

```rust
comptime struct Format { element: type, sentinel: usize }
const fn format(n: usize) -> Format {
    if n <= 255 { Format { element: u8, sentinel: 255 } }
    else { Format { element: usize, sentinel: n } }
}
comptime fn empty(comptime f: Format) -> f.element {
    f.sentinel as f.element
}
```

The supported `comptime fn` takes one compile-time record and casts one
of its `usize` fields to its projected result type, as above. The caller
supplies a direct producer call of the declared nominal record type.
Substitution produces an ordinary cast. Existing restrictions on casts
inside `const fn` bodies apply. No record, producer or projection function
can be used as a runtime value. The [boundary case](../tests/conformance/universes/format.vva)
uses `format(255).element` and `format(256).element` and sums the results
of the two calls to `empty` to get 511.

`type` means `type(0)`. A field declared `type(k)` holds a type of
exactly order k. Write `type(_)` to infer that order from every constructor
branch, including unused branches. A field cannot mix orders or leave
its order unresolved. A function type takes the maximum of the orders
of its parameters and result. An alias has its target's order. Storing
a type raises the required record order by one. This makes `Format`
order one and the [registry](../tests/conformance/universes/registry.vva)
that stores its type order two. A registry projection can name the
input record of a `comptime fn`. The [level rules](direction.md#levels-for-compile-time-records)
explain why a record cannot store its own type, even through aliases
or function signatures. Only ordinary runtime types can determine
concrete layouts.

### Scalar sizes

`std::mem::size_of::<T>()` and `core::mem::size_of::<T>()` produce a
`usize` literal for unit and the builtin integer, bool, char and float types.
Both Linux targets use the same scalar sizes, including eight bytes for pointer-sized
integers and zero for unit. These queries work in const functions and constant
initializers. An unrooted path follows ordinary type-namespace shadowing, and a
leading `::` selects the standard root. Aliases, generic parameters, aggregate
types and references remain unsupported.

Unparenthesized block forms in statement position end before a binary operator,
call or index that can start another expression; dot and ? continue the expression.
Parentheses, initializers, arguments, returns and operator RHS use value parsing.
Match arms follow this boundary and need commas after grouped/postfix expressions.
Implicit block statements must return unit or diverge; a semicolon discards any
value with normal cleanup. Unreachable statements, tails and definitions still check.

if let/while let lower to match/loop. A condition can chain them with `&&`, as in
`if let Some(x) = a && x > 2 && let Ok(y) = b`: later parts see earlier bindings, and every
way to fail reaches the one else after the earlier values drop.
[Chain cases](../tests/conformance/let_chains/). let else requires a diverging failure branch
and releases its initializer's temporaries before that branch runs. Option/Result
? lowers to early return; Result errors keep their type, convert &str through
the canonical String constructor, or convert through `From<source error>` for the
function's error type. The conversion applies only when both error types are known
with different heads (two nominal types or scalars) and the From implementation is
proved at the `?`; otherwise the types must be equal. An associated error type such
as `<u8 as FromStr>::Err` is normalized first; an error type still unknown when
argument coercions settle takes the enclosing error type. This also constrains
the result of a closure supplying the error, as in `input.map_err(|_| format!("bad"))?`.
Generic applications of one
nominal type (`W<A>` into `W<B>`) are still unified, not converted.

`'name:` labels a loop, while, for or block, and `break 'name`, `break 'name value`
and `continue 'name` leave or repeat that target from any depth. Values follow the
unlabeled rule: only a loop or a labeled block takes one. The nearest label of that name wins.
A closure starts a new scope, so its body cannot name an outer label, and a label
written in a macro is separate from its caller's. Directly inside a labeled block or a
while condition, a jump needs a label; continue cannot name a block. Every owner between
the jump and its target is dropped once. [Label cases](../tests/conformance/labels/).
Loop break values unify across exits. continue advances a for iterator; an inclusive
maximum endpoint does not overflow. Struct update evaluates explicit fields in
written order, then its base once, transferring only the remaining fields.

Integer/byte/character patterns accept inclusive, half-open and open literal ranges.
[Float ranges](../tests/conformance/float_ranges/ranges.vva) are the same comparisons; they never
match a NaN, so they never make a match exhaustive.
Empty/reversed ranges reject. Exhaustiveness unions intervals over the concrete
domain, including signed minima, u64::MAX and the Unicode surrogate gap; it never
enumerates the domain. Runtime/named endpoints need ordinary guards instead.
Every arm checks, including arms after a default and unused generic bodies.
Scalar reference matches read the referent and preserve mutable reborrows.

A bare pattern name first looks for a visible constant or constructor, including
imports, aliases and shorthand fields. This lookup also applies inside macros.
A constant or unit constructor tests the value even when its name starts with a
lowercase letter. A binding with `mut`, `ref` or `@` cannot shadow it. If several
glob imports supply the name, a plain name is refused as ambiguous, and an explicit
binding is refused only if the first import is a constant or constructor. Ordinary
locals can shadow other locals. An unresolved capital can bind in a plain `let`
or a parameter. In a `match`, `if let`, `while let` or `let-else`, qualify a
bare capitalized name or use an explicit binder such as `Other @ _`, `mut Other`
or `ref Other`. The same check protects unqualified unit variant names of
the matched enum regardless of capitalization.
[Pattern name cases](../tests/conformance/pattern_names/)

Nested tuple/struct/enum patterns, reference binding modes, or-patterns and guards
run in source order. Failed tests/guards do not move payloads. Guard bindings,
including Copy bindings, retain shared loans: guards cannot move affine bindings
or mutate a tested place/ancestor; unrelated untested fields remain writable.
A wildcard does not inspect storage, but naming an element checks its index:
`let _ = v[i];`, `match v[i] { _ => .. }` and an unused `..v[i]` trap R0003 out of
range ([cases](../tests/conformance/named_elements/)). Pure tests are cached; overlapping alternatives
retry guards in order. Shared pattern trees/continuations avoid static Cartesian
expansion, though effectful guards may visit many feasible choices.
A guard may consume an unbound owner: later discriminant-only tests use cached facts,
but later payload access still needs ownership. Internal lowering loops use checked
transfer depths; invalid depths reject even in unreachable IR.

Enums retain unit, tuple and named-field shapes. Named initializers execute in
written order and store in declaration order. Tuple/rest patterns select typed
prefix/suffix fields; unannotated lets preserve initializer binding mode.
Named patterns accept reordered/renamed/shorthand fields, wildcards and rest.
Names, completeness, duplicates, types and shapes all check. Unit/empty tuple
variants accept empty braces; nonempty tuple numeric-brace syntax is unsupported.
Enum fields inherit enum visibility; explicit field visibility is invalid.

ref/ref mut binds original storage; nonmoving matches preserve owner, mutability
and destruction timing. Distinct fields of one proven variant permit exclusive
borrows; other tags/same fields do not. Existing-place matches may move affine
fields and borrow disjoint fields together. Projected tag tests retain owner cleanup.
A selected constructor establishes its tag even if the pattern binds no fields.
When every arm is unguarded and each enum payload contains only bindings or
wildcards, lowering branches directly on the tag and binds within its checked
branch. An optional final plain binding/wildcard arm needs no condition.
Every variant arm retains its tag test, and a chain without a plain default
retains a failure trap, including a one-variant enum. Nested payload tests,
guards and arms after a default retain the general pattern path.

## Source graph and names

The owned loader reads inline/file modules, child.vva or child/mod.vva, and nested
directories through the source Directory. Missing, ambiguous and duplicate inputs
have distinct diagnostics. File identities survive into IR and diagnostics.
An unescaped reserved keyword in a module declaration produces `E_PARSE` at the
name token before the loader looks for a module file. ASCII raw identifiers
`r#name` use the same semantic name as `name`, including keywords such as
`r#type`, `r#mut` and `r#match`. Their complete spelling remains a distinct
identifier token and never selects keyword grammar. `r#crate`, `r#self`,
`r#Self`, `r#super` and `r#_` refuse during lexing, including unused macro
bodies and disabled declarations. Raw lifetime names remain explicitly unsupported;
they are never split into a different lifetime and punctuation sequence.
Semantic queries, checked rename/body transactions and source-unit manifests
retain complete raw-token extents. Renames compare normalized symbol names for
collisions, escape keyword path segments and recheck macro selection and meaning.
Raw attribute and primitive-type names normalize as ordinary names. In cfg,
`r#true` and `r#false` are names, not boolean predicates; these unconfigured
options retain the ordinary unsupported-cfg refusal.
include_str!("path") produces static UTF-8 text; include_bytes!("path") produces
a static reference to an exact-size byte array. Paths are literal, relative to the
containing file and beneath the granted source root. Missing/escaping paths reject;
invalid UTF-8 needs include_bytes. [Include case](../tests/reference/include.vva).
The same loader accepts outer and inner `doc = include_str!("path")` attributes.
Documentation is inert, but its included bytes and file identity remain source inputs
for replay, reusable builds, source units and checked edits. Disabled owners do not
expand their documentation macros or read the files. Other doc-value macros refuse;
use a literal string or the existing include_str form.

Attribute heads accept qualified paths, including an initial `::`. The exact relative
`rustfmt::skip` path is inert on items, fields, variants, statements, expressions and
match arms; inner forms are also inert. Raw path segments retain ordinary identity.
Unknown qualified attributes refuse with a located `E_UNSUPPORTED`, preserving
their possible producer footprint during partial checking. Ordinary unknown bare
metadata retains its existing parser tolerance; this does not provide external
attribute-macro or derive-helper semantics. Unknown selected cfg_attr payloads refuse
with `E_UNSUPPORTED`, including bare names. Unifying direct bare-attribute admission
requires an authenticated model of external derive helpers. Non-doc bare values keep
their single-token boundary, also for implemented conditional outputs. Leading `::`
does not select the tool prelude. Arguments, including empty parentheses, on rustfmt::skip remain an
explicit valvalia boundary: Rust accepts those tool inputs. Inner tool attributes
and several expression placements are valvalia extensions to stable Rust.

Resolution uses declaration/module identities, lexical scopes, aliases, qualified
crate/self/super paths and prelude priority. Local declarations shadow prelude and
intrinsic spellings. Private, pub(self), pub(super), pub(crate), pub and ancestor
pub(in PATH) visibility applies to items, construction, fields, methods and re-exports.
Ancestor restrictions resolve once to actual ancestor modules; aliases/imports
cannot redefine the region. Unsupported/widening visibility rejects.

A named import checks visibility separately in the type, value and macro
namespaces. For example, a [public function](../tests/conformance/import_precedence/visibility_value_only.vva)
can share its name with a private module. Another module can import the function
while the [private qualifier](../tests/conformance/import_precedence/visibility_hidden_prefix.vva)
remains inaccessible. A [grouped `self` import](../tests/conformance/import_precedence/visibility_self_private.vva)
also checks the visibility of the module before `self`. When no binding is
visible, the import fails even if unused.

Aliases preserve nominal identity; sibling declarations with equal spelling remain
distinct. Struct/enum constructors follow transparent alias/import chains, preserving
visibility and written evaluation order. Constructor parameters bind separately
from caller parameters. Fixed/reordered/nested alias arguments participate in normal
structural constraints. Type aliases create no tuple constructor in the value
namespace: use the original constructor or a use alias. Variants are constructors
or patterns, never types; suffixes cannot reuse an enclosing enum's type identity.
A path such as `Alias::member` names the member of the alias's target, also for a
[primitive type, Vec, array or an alias whose arguments are left out](../tests/conformance/trait_paths/alias_heads.vva).

Explicit declarations/imports shadow module/enum globs. Unused glob ambiguity is
allowed; conflicting use is diagnosed. Public globs preserve private binding
restrictions. Block imports are hoisted over their entire lexical block and nested
blocks, not neighboring functions. Within the value namespace, a block's explicit
import precedes its globs and both precede inherited locals, including function
parameters and macro-generated locals. A local declared in that block takes
precedence only after its initializer; an inner block applies the same rules
again. Definition inference, closure captures and lowering share this lookup.
Const-generic value parameters follow the same rule: a module constant imported
into a block replaces a parameter of the same name in lengths, repeat counts and
const arguments.
Type-only and module imports do not hide value locals. Binding patterns still
distinguish declarations from constant/constructor patterns; the local-shadowing
rule does not make an imported constant a freely shadowable binding.
Qualified paths retain module meaning. use Trait as _ adds method evidence
without a name. Generic parameters retain original lexical/file scope and shadow
unrelated declarations, not resolved nominal/intrinsic identities.

Types/instances use structural declaration/child IDs and substitutions. Printable
names, including compact child IDs, are labels rather than semantic identity.
Source configuration is an explicit invocation input. `--debug-assertions on|off`
selects `cfg(debug_assertions)`; omission means on, independently of optimization,
compiler build flags and environment variables. The value applies to the consumer,
source library, selected macro providers, runtime sources, source units and test
workers. Program directories accept the same option. Checked edits and comparisons
use the selected configuration on both sides; they establish that configuration's
meaning, not acceptance of every other configuration.

Outer `#[cfg(...)]` selects supported declarations, statements and match arms
before resolution.
Bare `cfg!(...)` returns an ordinary boolean; both branches of an ordinary `if`
still undergo name, type, ownership and capability checking. Predicates compose
through `all`, `any` and unary `not`, with comma separators and optional trailing
commas. For Linux builds the selected target sets `target_arch` to `x86_64`
(default) or `aarch64`. Both use `target_os = "linux"`.
`--target aarch64-macos` selects `target_arch = "aarch64"` and
`target_os = "macos"`. All three use the Unix family, 64-bit pointers
and little-endian ordering. cfg(doctest), cfg(doc)
and feature predicates remain false in ordinary commands. cfg(test) holds in the
tested crate while `valvalia test` runs #[test] functions, and nowhere else: not in
the library, macro providers or files with `// expect:` cases. Explicit doc=false
and doctest=false inputs are bound alongside debug_assertions in replay, snapshots,
reusable units and edits; no documentation-generation mode is provided. String-valued
doc and doctest remain explicit unsupported boundaries; Rust accepts them as unset
options. Unknown predicates,
malformed forms, duplicate option values and a configuration flag on program IR
without `--runtime-source` refuse.
With an explicit source runtime, the flag selects only that runtime's configuration;
program IR retains its already-selected meaning and carries no configuration authority.
A separately serialized program must receive the same external runtime source and
configuration to reproduce a source invocation using a custom runtime. The source snapshot,
frontend checkpoint, whole-program/unit cache keys, and query selectors bind the
value; exact macro-origin replay reparses with that same explicit input.
`debug_assert!`, `debug_assert_eq!` and `debug_assert_ne!` mean `if cfg!(debug_assertions)`
around the assert of the same form, as in Rust. With the option off the operands
are still checked for names, types, ownership and capabilities, but nothing is
evaluated.

Outer `#[cfg_attr(predicate, attr1, attr2, ...)]` and inner `#![cfg_attr(...)]`
select zero or more attributes through the ordinary attribute parser and implemented
attribute processing. Conditional outputs have stricter unknown-head admission than
legacy ordinary bare metadata: selecting an unknown payload refuses rather than
silently accepting it. A comma after the predicate is required; an empty payload and a trailing
comma are accepted. Selected nested cfg_attr expands in authored order at
any nesting depth. An earlier cfg exclusion stops later cfg_attr predicate
evaluation. Attribute admission and documentation producers
wait until the complete owner is selected, so excluded owners perform no include
reads or macro expansion. Inactive payloads still validate generic attribute syntax
under a parser checkpoint; their nested token-tree inputs remain opaque. Value
expressions are syntax-checked without evaluating their own attributes, and all
speculative syntax, token, macro and diagnostic state is discarded. Expanded
attributes retain the complete authored wrapper for partial source replay and use
the original payload tokens for diagnostics and include provenance. Selected
unsupported payloads retain conservative refusals and producer footprints;
inner cfg, conditional variants and unsupported derive forms keep their existing
boundaries. [Named and tuple fields](../tests/conformance/pass/cfg_fields.vva)
in struct and enum declarations use the same predicates. Excluded fields are
parsed for syntax and discarded before resolution and tuple numbering. Enabled
fields still count toward constructor arity.

Excluded declarations never enter resolution. Disabled declarations check recognized
syntax with speculative syntax, token and macro state rolled back; unsupported grammar
retains its balanced-token boundary. Disabled statements must parse as
statements, but contribute no bindings, macro expansions or source loads. Removing
a final statement can expose a preceding block expression as the block's value;
a surviving semicolon still discards that value, including across macro splices.
Statements also accept inert `rustfmt::skip` and lint attributes. The
`allow`, `warn`, `deny`, `forbid` and `expect` lists can contain lint
names, tool paths such as `clippy::or_fun_call`, and a final string
`reason = "..."`. They are also accepted on expressions, match arms, fields
in declarations, constructors and patterns, variants and items. Selected lint
attributes retain their authored extent and do not change emitted IR. Unknown
non-lint attribute refusals are unchanged.
Match arms accept outer `#[cfg(...)]` with the same predicates. Disabled arms
must parse as arms and contribute no names, macro expansions or pattern coverage.
Enabled arms keep their source order and ordinary guard, ownership and exhaustiveness rules.

### Core prelude and allocation

An authored `#![no_std]` in the crate header selects the core prelude for that
crate and its modules. A selected `cfg_attr` payload has the same effect,
including `#![cfg_attr(not(feature = "std"), no_std)]` when features are unset.
The supported core traits, `Option`, `Result` and their variants retain the same
declarations as their standard-library reexports. The core prelude includes
[shared and mutable iteration](../tests/conformance/prelude_names/no_std_iter_sources.vva)
and [iterator adapters and consumers](../tests/conformance/prelude_names/no_std_iterators.vva)
without introducing names for their implementation traits. The implicit `std` name,
`Vec`, `Box`, `String`, `ToOwned` and allocation/output macros are absent.
Ordinary local declarations and imports can supply their own names.

`core::` and `::core::` select the embedded core namespace. An authored
`extern crate alloc;` exposes `alloc` with checked `vec`, `boxed`, `string`,
`borrow` and ordered collection items. Import these explicitly, for example
`use alloc::vec::Vec;`. An `as` clause sets the exposed name. Crate-root
declarations also contribute that name to the crate's external prelude, so
child modules can use it directly or with an initial `::`. Nested module and
block declarations use their ordinary lexical scope and visibility. An explicit
`extern crate std;` or renamed declaration restores that namespace without
changing the core prelude. The embedded-crate declarations here expose ordinary
items. Importing their macros, including via `#[macro_use]`, remains a separate
language boundary.

These namespaces share the checked source library and existing IR operations.
`core::str::from_utf8` resolves to the checked source function, which can be
imported under an alias. `std::str::from_utf8` is the same function.
An entry still declares each capability in its signature. A missing external
name refuses at the use site. An explicit std alias retains the capability
diagnostic for ambient operations. Partial checking replays the exact crate
attribute wrappers and selected import statements before checking a dependency
closure. Compiler-owned Default, Debug and Hash derive paths continue to select
their canonical library declarations under either prelude.
A [qualified derive](../tests/conformance/pass/qualified_derives.vva)
must resolve to the corresponding standard trait. A user trait with the same
final name cannot supply a derive.

## Ownership, storage and views

### Immutable statics

`static NAME: Type = initializer;` declares a typed immutable object in the
program image. The initializer is evaluated at compile time from closed data
expressions. Calls to `const fn` have the same result limits as in module constants.
Scalars, fixed arrays, tuples, inert structs and inert
[enums](../tests/conformance/pass/static_enums.vva), `Option` included, are supported,
along with literal `&'static str`, byte arrays, byte slices and string tables
such as `static NAMES: &[&str] = &["one", "two"];`. Scalar static values can
initialize constants. A literal `usize` static can supply an array length.

Reading a Copy static copies its value. `&NAME` and shared references to its
fields borrow image storage and can be returned as `'static`. Reading a
non-Copy static by value would move out of immutable storage and is refused.
Borrowed string and byte tables use immutable backing storage in the image.
References to another static in an initializer require checked relocation
support.

`static mut`, statics with interior-mutable types such as `Cell`, `RefCell`
and atomics, and `thread_local!` are refused. Pass mutable module state
explicitly through function signatures.

Scalars/shared references are Copy. Nominal types require a valid Copy derive or [implementation](../tests/conformance/trait_resolution/written_copy.vva); a derived trait asks for the same trait of every type argument, also where no field stores one ([cases](../tests/conformance/trait_resolution/derived_arguments.vva));
otherwise even scalar-only aggregates move. `Self` in a field is the declared type with its own parameters, as in
`struct Node<'a, T> { item: &'a T, next: Option<Box<Self>> }` ([cases](../tests/conformance/nominal_self/)); a bound of the declaration cannot use it yet.
Box/Vec own contents. Arrays have fixed
length: repeats evaluate the seed once, copy it without Clone for counts >=2,
move it for one, and evaluate/destroy it for zero. Repetition is compact IR/native
loop work; interpreted elements are independent. Repeated Vec literals instead
evaluate element/count once, Clone all but the final element and move it last;
zero still evaluates/destroys the seed.

Partial moves can be reinitialized. Custom Drop excludes Copy/partial moves,
runs before owned fields and executes on normal early return/break. Source cannot
call Drop directly. One Drop implementation covers every application of its struct
or enum, also when named through an alias. Concrete or repeated arguments and
non-nominal targets are refused. So is an implementation with a bound, `Sized`
requirement or lifetime relation that does not follow from the declaration:
write `struct G<T: Copy>` before `impl<T: Copy> Drop for G<T>`. The check does not
derive every consequence of a declaration; leave out a redundant bound it refuses.
Ordinary structural drops destroy fields/elements in
declaration order and skip moved fields. For a definitely present fixed-array
owner with possible partial moves, source lowering partitions the array around moved
slots and drops those partitions from right to left (while intact ranges drop
in increasing index order), recursively for nested arrays. The same holds for an
array [inside a struct, tuple or box](../tests/conformance/affine_arrays/inside_owner.vva):
the owner's fields go in declaration order, and the rest of the array from right to left.
So does an array [in an enum variant](../tests/conformance/affine_arrays/inside_enum.vva),
unless the function moves parts out of two variants of the enum, moves the enum whole on
another path, borrows it exclusively or writes to a part of it. Its rest then still drops
from left to right.
The slots that divide the array are those which the function moves
[anywhere](../tests/conformance/affine_arrays/rest_order_other_paths.vva), also on a path that
does not reach this drop. An array is divided where it, or a part of it, can be gone at the drop.
All `return`s of a function count as one drop of an owner, as do all breaks out of a loop and all
its continues; the end of a block is a drop of its own. An array that is whole on every path there,
as after a replacement, drops from left to right.
Where another path moves the array whole, that move takes the slots one by one. It stays one move,
and the rest then drops from left to right, above 64 slots, through a box, an enum or a struct
that cannot be put together here, and where a variable is declared without a value.
Conditional holes use checked `drop-if`; the remaining owner shell is still retired. This matches
the measured Rust 1.101 drop elaboration
([array qualification](../tests/affine-arrays/README.md)).
At scope exit, elaboration refuses a shared fixed-array cleanup with
`E_UNSUPPORTED` when one incoming path moves the whole owner and another moves
only part of it. For a struct, tuple or box, and for
[an array in one](../tests/conformance/affine_arrays/reject_whole_or_part_field.vva), this applies
[when the element drops can be seen](../tests/conformance/affine_arrays/reject_whole_or_part_struct.vva)
and some path can leave two pieces of the array that Rust drops from right to left: an
element that the function moves elsewhere, or a run of elements between those.
[One piece](../tests/conformance/affine_arrays/whole_or_part_one_piece.vva) is accepted there.
Keep the owner present at shared cleanup or move it wholly on
every branch. The arms of a match on an array temporary may differ in this way, up to
64 slots in all where dropping an element runs code.

#### Temporary scopes

A temporary is dropped at the end of the smallest of these scopes around it, as in
Rust's 2024 edition, and the temporaries of one scope in reverse order of creation:

| Scope | Its temporaries end |
| --- | --- |
| A statement, and the initializer of a `let` | At its end. |
| The tail expression of a block or a body | Before the locals of the block. |
| The condition of `if` or `while`, a match guard, each operand of `&&` and `\|\|` | Before the branch, the body, the arm or the other operand. |
| `if let`, with its then block | After the then block, or before the `else`. |
| `while let`, with its body | At the end of each round, and when the loop ends. |
| `for` | The sequence or the bounds: when the loop ends. |
| A match arm | At its end. |
| `assert!`, `assert_eq!`, `assert_ne!`, `format!` | With the macro. |

Nothing else is such a scope. The scrutinee of a `match`, an operand, a call argument, a
receiver and the value of an assignment leave their temporaries to the scope around them:
in `(match lock() { _ => 1 }) + read()` the result of `lock` is dropped after `read`. What the
arms do not move out of a scrutinee is a temporary of that kind too. A value that still
borrows from a temporary cannot leave its scope: `E_BORROW`.

valvalia has no editions. It takes the 2024 rules for all programs because the 2021 rules
differ only in two places, block tails and the `else` of an `if let`, and there keep a
guard or a borrow longer than its text suggests. Traps bypass all cleanup.

A jump leaves the scopes from the inside out: first the temporaries of the statement, then
those that a `let` extends, then the locals of the block. A reference inside a tuple ends
with its last use, also where another field of the tuple is dropped later. If that other
field holds a view too, what it points into stays borrowed until the drop. This follows what
each field can point into, not a type written for the local: after `let p: P = (guard, &n)` with
`type P<'a> = (Guard<'a>, &'a u64)`, `n` may change once `p.1` is no longer used, where Rust
refuses (E0506). The result of a call follows the lifetimes in the signature.
[Cases](../tests/conformance/temporary_scopes/).

Two orders still differ from Rust's. When a jump leaves an unfinished tuple, array or call,
as in `(a(), b().find()?)`, Rust drops the finished operand `a()` before the temporary
`b()`; valvalia drops the younger `b()` first. When one arm moves an element out of an array
inside a tuple, an enum or another array, the elements that another arm leaves in place are
dropped from the first to the last; Rust drops them from the last to the first.

A borrowed constant in a `let` initializer lives to the end of the block when the
new binding still refers to it, as in `let v: Vec<&dyn Fn(i32) -> i32> = vec![&|x| x + 1];`.
Constants are literals, tuples and arrays of them, named constants of a `Copy`
type, function names and closures without captures. A shared borrow made by
a method or projection can also keep a constant array or plain record, including
one holding string literals. This covers [searching a constant array](../tests/conformance/let_temporaries/constant_receivers.vva)
with `let item = DATA.iter().find(test)?;` and [borrowing a row](../tests/conformance/let_temporaries/constant_rows.vva)
with `let item = TABLE[i].last().unwrap();`. The index can be computed at run
time. An [exclusive borrow](../tests/conformance/let_temporaries/reject_mutable_row.vva)
or an [element computed at run time](../tests/conformance/let_temporaries/reject_runtime_row.vva)
prevents this extension. Rust gives these constants static storage.

Where a reference can leave its statement (the tail of a block, an arm, `return`,
`break`, an assignment, a `let` initializer, a stored argument or a `&'static T`
parameter or field), a constant behind `&` is image data and the reference may be returned, as in
`fn first(v: &[i64]) -> &i64 { v.first().unwrap_or(&0) }`. Such a constant is built
from scalar literals, operators, tuples, arrays, plain structs and named constants
([cases](../tests/conformance/let_temporaries/constant_leaves.vva)).
Borrowing a [field or element](../tests/conformance/let_temporaries/constant_parts.vva)
stores the whole constant in the image. A runtime index keeps its usual bounds check.
Returning a [reference stored in a constant](../tests/conformance/let_temporaries/constant_reference_result.vva)
uses the image of its referent. For a [borrow of an associated constant](../tests/conformance/let_temporaries/trait_constant_reference.vva)
such as `&<T as Flag>::VALUE`, each instance uses the selected implementation's
initializer. A local copy still ends with the block.

In a whole program, a shared borrow of a [constant array of string literals](../tests/conformance/let_temporaries/text_tables.vva)
such as `&["Fenn"]` can use image storage for both the array and its text.
A [stored `&'static [&'static str]`](../tests/conformance/static_fields/text_slice.vva)
requires static storage for the slice itself, even if every element of a
[local array](../tests/conformance/static_fields/reject_text_slice.vva) is a literal.
An array built from a [runtime argument](../tests/conformance/let_temporaries/reject_text_argument.vva)
keeps its ordinary temporary lifetime. Separately linked source units also
keep the temporary because their image data must be pointer-free.

A [unit variant](../tests/conformance/let_temporaries/enum_fallback.vva) such as
`&Leaf::Blank` or `&None` can supply a shared fallback. Its image holds only
the tag, even when another variant holds a reference. This also works for
[arrays of unit variants](../tests/conformance/let_temporaries/enum_tables.vva)
in separately linked units. The enum must still have an immutable image type.
A [runtime element](../tests/conformance/let_temporaries/reject_enum_argument.vva)
keeps the array local. Choosing a constant fallback still requires the
[other input](../tests/conformance/let_temporaries/reject_enum_fallback.vva)
to live as long as the returned borrow.

Other aggregates with embedded references and receivers without a written
`&` as in `[1, 2].get(0)` still keep their temporary lifetime.

In a `let`, the operand of a `&` that the initializer returns directly, inside a
tuple, array, struct or constructor call such as `Some(&x())`, or as the value of a block,
an `if` branch or a match arm, and a value bound by `ref`, last for the block of the
`let`, with the storage below a borrowed field, element or
dereference. Every other temporary ends with the statement, as in Rust: `let (a, _) =
(&x(), y());` drops the result of `y` there. One exception keeps programs accepted:
beside such a borrow, or in a let else, a temporary whose destruction runs no code and
releases no guard or authority keeps its memory until the block ends. A reference that
different branches or arms lend from owners of their own keeps those owners, but reading
through it refuses with `E_MOVE`: the checker cannot tell which owner exists.
[Cases](../tests/conformance/let_temporaries/).

`let a;` takes its type from the first assignment
([case](../tests/conformance/let_temporaries/inferred.vva)). A pattern without an
initializer, such as `let (a, b);`, is refused.

References have local, parameter or immutable-static origins. Mutable references
are exclusive; proven distinct fields may be borrowed together. View structs/enums
may live in locals, parameters and results. Box, Vec and owned arrays may store
shared references, including nested view aggregates. Mutable references, guards,
references obtained through guards and function references cannot be stored in
these containers. Cell and RefCell payloads must stay free of views.
Each reference leaf retains its own possible sources and parent dependencies.
Moves, construction, assignment, clone and replacement preserve the complete leaf
inventory; inactive enum alternatives carry checked absence evidence.

A sequence shares one set of possible origins for each reference field across
all slots. The same rule applies at every depth of a recursive owner, such as
a boxed expression tree. A push, element replacement or branch can add sources.
Popping, clearing or overwriting a slot keeps them. Drop or replace the whole
container to release its loans. A copied element keeps its own loan, even after
the container ends. Scope cleanup can release a container ahead of an earlier
cleanup when it has no observable destructor or authority effect and no live
dependent needs its storage. A generic adapter that returns both a sequence
and values derived from it keeps those bounds. For example,
[`flatten`](../tests/conformance/nested_references/flatten_owned_options.vva)
consumes the sequence of optional references and keeps their sources borrowed.

When a [shared slice and a copied element](../tests/conformance/own_stores/slice_result.vva)
name the same result lifetime, the slice already keeps its elements' loans
live. The [slice must stay borrowed](../tests/conformance/own_stores/reject_slice_owner.vva)
until the last use of that result. With [separate lifetimes](../tests/conformance/own_stores/slice_separate.vva),
the copied view can outlive the slice.

For a [stored slice of shared views](../tests/conformance/own_stores/shared_slice_store.vva)
such as `&'a [&'a str]`, each slot holds a reference to text. Reading the
slice length through a mutable receiver leaves those slots in place. The caller
[keeps the slots borrowed](../tests/conformance/own_stores/reject_shared_slice_store.vva)
while the stored slice is in use.

A named lifetime can link a setter's input to a stored view. For instance,
`fn add<'a>(v: &mut Vec<&'a str>, s: &'a str) { v.push(s); }` keeps the source
of `s` borrowed by the caller's vector. Independent elided lifetimes do not
authorize that store. The compiler also derives contracts for generic value
transport. A method may store one shared view of its receiver in another field of
the same or a shorter declared lifetime, as in `self.now = &self.source[a..b]` or
`self.names.push(name)`. The body shows which fields it exchanges. The caller then
keeps the source borrowed for as long as the stored view lives, also after
`source` itself is replaced ([cases](../tests/conformance/own_stores/)).
If a body can copy a view from one field into a second and from there into a
third, the third field keeps [both possible sources](../tests/conformance/own_stores/nested_exchange.vva).
Each transfer still needs [compatible lifetimes](../tests/conformance/own_stores/reject_nested_exchange.vva).
In a nested match, [one field can be edited using another](../tests/conformance/own_stores/nested_binding.vva).
[Replacing the enum](../tests/conformance/own_stores/reject_nested_binding.vva) while the field is still borrowed is an error.
When a [shared field and a view behind it](../tests/conformance/own_stores/shared_store_bound.vva)
share another field's lifetime but neither can supply its value, the shared field
[keeps the lifetime bound](../tests/conformance/own_stores/reject_shared_store_bound.vva).
A view of an owned field stored through an exclusive reference keeps that reference's loan:
the owner's name can neither read nor replace the view
([refusal](../tests/conformance/own_stores/reject_owner_write.vva)). See
[word splitting](../tests/conformance/container_views/words.vva),
[map entries](../tests/conformance/container_views/map_before_text.vva) and
[recursive storage](../tests/conformance/container_views/recursive_expr.vva).

A helper may return [a mutable container and a value to insert](../tests/conformance/container_views/returned_storage.vva)
together. When the body returns the whole container, the caller can track
each field of the value separately. This lets a [map entry](../tests/conformance/container_views/entry_keys.vva)
store two references of the same type with independent lifetimes.
[Swapping them](../tests/conformance/container_views/reject_returned_storage_swap.vva)
still requires each reference to live long enough for its new position.
The signature can keep a source [borrowed even before insertion](../tests/conformance/container_views/reject_stored_sibling.vva).

A destructor may store a view in the value it ends
([case](../tests/conformance/container_views/drop_inside.vva)), but not behind a
reference in that value: the code that drops it would not learn of the new borrow
([generic](../tests/conformance/container_views/drop_outside.vva),
[direct](../tests/conformance/own_stores/reject_destructor.vva)). rustc accepts
the second form if the source outlives the storage. It may not lend one field to
another either, because the fields are destroyed one by one afterwards
([refusal](../tests/conformance/container_views/drop_lends_itself.vva)).

Whole-array/Vec slices, view aggregates and implicit mutable reborrows are supported.
A method on `Slot<'a>` can [reborrow its mutable field](../tests/conformance/loan_ancestry/child_guard.vva)
with `fn child(&mut self) -> Slot<'_>`. The child borrows the parent until
its last use, so [using the parent in the meantime](../tests/conformance/loan_ancestry/reject_child_guard.vva)
is refused. This reborrow cannot promise [the longer lifetime of the stored field](../tests/conformance/loan_ancestry/reject_child_inner.vva).

A function that takes a struct by value can return [the `&mut` in one of its fields](../tests/conformance/loan_ancestry/owner_released.vva)
while the other fields are dropped, unless [a `Drop` can still use it](../tests/conformance/loan_ancestry/reject_owner_destructor.vva).
Declared &[T]/&mut [T] arguments can infer T from array/Vec references, including
aliases; trait matching still uses exact equations. A bare generic T moves a
mutable reference. Actual reference annotations/parameters/results can authorize
coercion; inferred type equality alone never converts a move to a reborrow.

| View operation | Meaning and checked lowering | Rejection or rewrite |
| --- | --- | --- |
| Range indexing | start..end, ..end, start.., .., start..=end and ..=end on arrays, Vec, slices, str and canonical String. Base/start/end execute once in order; establish the source loan before bounds. Nested ranges compose extents. | Exclusive requires start <= end <= length. Inclusive checks end < length before addition, even for a [stored range ending at `usize::MAX`](../tests/conformance/library_slice4/stored_inclusive_end.vva), then start <= end+1. Invalid bounds or non-UTF-8 text endpoints trap R0003. |
| Mutable ranges | Preserve owner/parent loans and conservative footprints, even when empty. | Numeric bounds do not prove two mutable ranges disjoint. Mutable text remains unsupported. |
| Literal fixed-array borrows | `&cells[k]` and `&mut cells[k]` use a checked slot projection when `k` is an in-bounds integer literal. Distinct slots can be borrowed mutably at the same time. | Same-slot loans conflict when either is exclusive. Dynamic indices can overlap every slot. An out-of-bounds literal retains the ordinary indexed access and its R0003 trap. |
| `split_at_mut(k)` | Vec, fixed arrays and mutable slices lend two mutable slices covering `[0, k)` and `[k, len)`. Either half can be empty. No element is copied or moved. | A cut beyond the length traps R0003. The owner cannot relocate, rebind or be accessed through overlapping loans until both results and descendants end. |
| `disjoint_mut(i, j)` | Vec, arrays and slices return a tuple of two mutable element references from one checked exclusive slice operation. Affine payloads need no Copy bound. | Equal or out-of-bounds indices trap R0003. The owner cannot relocate, rebind or be accessed through overlapping loans until both results and descendants end. |
| Returned views | Every leaf declares possible input leaves or static origin; exact maps retain selected referents, bounded maps permit descendants. Complete unique coverage and every candidate check at calls/returns. | Concrete type equality does not establish generic T-to-T origin transport. Bounded footprints do not create exact storage identities. |
| Reference-bearing replacement | Returns old provenance and installs new provenance; initialized borrowed/indexed storage stays initialized while the separate old owner is destroyed. | Reference-field writes must preserve enclosing source/exclusivity contracts. |
| External parameter writes | May clear a leaf, keep its entry origin, move a shared view within its old referent, or store a shared view from its declared inputs. A parser can therefore advance its own remainder: `self.rest = &self.rest[1..]` ([case](../tests/conformance/container_views/cursor_words.vva)). Direct calls add declared origins to caller storage. | A different origin without a checked store contract gives E_BORROW. So does a step to an object behind another reference, such as the next node of a list of references ([refusal](../tests/conformance/container_views/cursor_list.vva)). An erased callable or dynamic method cannot carry a store contract. |
| Writes through opaque results | Reference-free writes preserve sibling leaves/tag facts. Distinct fields of one returned `&mut` can lend their [cells](../tests/conformance/loan_ancestry/fields_below_cells.vva) and [counted handles](../tests/conformance/loan_ancestry/fields_below_handles.vva) independently. Shared container writes add origins to every matching leaf under the bound. Other reference-bearing writes require an exact destination identity. | A conservative alias footprint cannot authorize clearing sibling reference evidence. Mutate through the original exact place. |
| Holder lifetime | A reference ends after its last use on each path, as in Rust. This does not depend on the block it was declared in: a loan can end inside an inner block, in one arm of a `match` while another arm still uses it, or before a loop repeats ([block](../tests/conformance/loan_ancestry/path_outer.vva), [arm](../tests/conformance/loan_ancestry/path_arm.vva), [else if](../tests/conformance/loan_ancestry/path_else_if.vva)). A parameter that only one arm moves ends in the others, so `if f { a } else { b }` can choose between two `&mut` parameters ([case](../tests/conformance/loan_ancestry/chosen_parameter.vva)). The same holds for every local whose destruction only frees memory, such as `Option<&T>`, a tuple of views, an iterator or a parser over borrowed input ([case](../tests/conformance/loan_ancestry/holder_named_tuple.vva)), `Vec<&T>`, `HashMap<&str, T>` or a struct with a view and a `String` ([vector](../tests/conformance/loan_ancestry/path_owned_views.vva), [map](../tests/conformance/loan_ancestry/storage_hash_map.vva), [match](../tests/conformance/loan_ancestry/storage_match_enum.vva)), and for unnamed values ([match](../tests/conformance/loan_ancestry/holder_match_move.vva), [let else](../tests/conformance/loan_ancestry/holder_let_else.vva)). Such a value then also frees its memory there, not at the end of its scope. Assigning a new value to the whole local ends the need for the old one ([case](../tests/conformance/loan_ancestry/path_overwrite.vva)), also when each arm of a branch does it ([arms](../tests/conformance/loan_ancestry/join_replaced.vva)); if a path keeps the old value, or only a field is replaced, the loan stays ([one arm](../tests/conformance/loan_ancestry/join_replaced_one_arm.vva), [field](../tests/conformance/loan_ancestry/join_replaced_field.vva)). A reference field of a tuple that ends by itself, because another field has a destructor, gives up the old loan when it is replaced. A later use on the same path, or in the next turn of a loop, keeps the loan ([after](../tests/conformance/loan_ancestry/path_outer_kept.vva), [next turn](../tests/conformance/loan_ancestry/path_next_turn.vva)). So does a live value derived from it. A declared lifetime counts as a use where it is declared ([case](../tests/conformance/loan_ancestry/path_annotation_unread.vva)). | A value with a destructor of the program or a guard anywhere in it lasts to the end of its scope, and that end uses the references in it ([refusal](../tests/conformance/loan_ancestry/storage_destructor.vva)). So does an iterator over the references of an array or a BTreeMap that it owns, as in Rust ([array](../tests/conformance/loan_ancestry/reject_array_iterator.vva), [map](../tests/conformance/loan_ancestry/reject_map_iterator.vva)); that of a Vec, HashMap or VecDeque ends after its last use ([case](../tests/conformance/loan_ancestry/storage_owning_iterators.vva)). End such a value's scope before exclusive access. A list that such a value points into may be declared before it and filled from in a loop ([case](../tests/conformance/loan_ancestry/scope_end_loop_filled.vva)); a list declared after it is gone when its destructor runs ([refusal](../tests/conformance/loan_ancestry/reject_scope_end_loop_filled.vva)). After a join, a reference may point to any owner that a path gave it ([refusal](../tests/conformance/loan_ancestry/path_joined.vva)). A reference result of a generic iterator adapter such as `iter().find(..)` keeps its iterator through arms that may bind its payload; `{ let saved = expression; saved }` ends the iterator before a later match on the result ([associated](../tests/conformance/pass/iterator_saved_in_impl.vva), [generic](../tests/conformance/pass/iterator_saved_generic_find.vva), [closure](../tests/conformance/pass/iterator_saved_generic_closure.vva)), and a live payload still borrows the source ([refusal](../tests/conformance/fail/iterator_saved_live_payload.vva)). Before returning a sliced owner, compute a scalar result inside { let view = &owner.bytes[range]; view.len() }, then assign it outside that scope. |
| Receiver reads in arguments | The arguments of a `&mut self` call may read the receiver, as in `self.add(self.get())` or `v.insert(v.len(), x)`. The receiver's place, including an index and its bounds check, is evaluated first; the exclusive borrow begins at the call ([self](../tests/conformance/receiver_reads/self.vva), [order](../tests/conformance/receiver_reads/order.vva), [bounds](../tests/conformance/receiver_reads/trap_index_first.vva)). It holds for owned values, references, fields, elements, boxes, captures, bounds and trait objects. An argument may also use a sibling field of the receiver exclusively ([case](../tests/conformance/receiver_reads/disjoint.vva)). A variable or field of type `&mut T` passed as an ordinary argument follows the same rule: `g(v, v[0])` ([case](../tests/conformance/receiver_reads/passed_reference.vva)). A written `&mut` borrows at once ([case](../tests/conformance/receiver_reads/reject_passed_borrow.vva)). | An argument may not change, move or exclusively borrow the receiver ([call](../tests/conformance/receiver_reads/reject_exclusive.vva), [assignment](../tests/conformance/receiver_reads/reject_assign_field.vva)), nor still borrow it at the call ([view](../tests/conformance/receiver_reads/reject_kept_view.vva)). An argument that reads the receiver may not also point a reference on its path elsewhere, or use what lies beside the receiver behind such a reference exclusively; rustc accepts both ([case](../tests/conformance/receiver_reads/retarget.vva)). rustc refuses three forms accepted here, because it reaches the receiver through a call: an element of a Vec ([case](../tests/conformance/receiver_reads/vec_index.vva)), a slice method on a Vec ([case](../tests/conformance/receiver_reads/swap_vec.vva)) and a RefMut guard ([case](../tests/conformance/receiver_reads/refmut_guard.vva)). |
| Nested indexing | Each earlier bounds check runs [before the next key](../tests/conformance/receiver_reads/index_prefix_trap.vva). The check also precedes an early exit from a [key](../tests/conformance/receiver_reads/trap_index_question.vva) or an argument to [push](../tests/conformance/receiver_reads/trap_index_push.vva) or [split_at_mut](../tests/conformance/receiver_reads/trap_index_split.vva). The key may [read the slice](../tests/conformance/receiver_reads/index_prefix.vva). | It may not [replace a slice](../tests/conformance/receiver_reads/reject_checked_prefix.vva) that supplied a length for an earlier check. The check borrows the row, so a live exclusive view into the array can [prevent the check](../tests/conformance/receiver_reads/reject_index_alias_array.vva) where Rust accepts it. |
| Index of a Vec | The base is taken before the index. Its original length determines whether the access is valid ([shorter replacement](../tests/conformance/receiver_reads/index_shorter.vva), [longer replacement](../tests/conformance/receiver_reads/index_longer.vva)). `s[{ s = &other; 0 }]` reads the Vec that `s` named before ([case](../tests/conformance/receiver_reads/index_retarget.vva), [rows](../tests/conformance/receiver_reads/index_retarget_row.vva)). The index may read the Vec and change sibling fields ([case](../tests/conformance/receiver_reads/index_reads.vva)). The argument of `push`, `split_at_mut` and `disjoint_mut` follows the same order ([push](../tests/conformance/receiver_reads/push_retarget.vva)). A plain array or slice is read after its [index](../tests/conformance/receiver_reads/index_order.vva). | The index may not change the Vec, directly ([case](../tests/conformance/receiver_reads/reject_index_clears.vva)), through a reference, a closure ([case](../tests/conformance/receiver_reads/reject_index_closure.vva)) or a method of its owner. Nor may it assign an exclusive reference on the way to the Vec; rustc accepts that ([case](../tests/conformance/receiver_reads/reject_index_retarget_mut.vva)). rustc refuses `b[b.len() - 1] = 5` on a Vec, which is accepted here ([case](../tests/conformance/receiver_reads/index_reads_written.vva)). |
| Operand temporaries | Temporaries of an `if` condition or a left operand of `&&` or `\|\|` are dropped before the branches or the right operand, so a destructor or a `RefCell` guard there finishes first ([order](../tests/conformance/loan_ancestry/operand_drop_order.vva), [guard](../tests/conformance/loan_ancestry/operand_guard.vva)). | Others last for their [scope](#temporary-scopes). |

Loans of distinct fields of the same returned `&mut` can be held together
in a [pair or record](../tests/conformance/loan_ancestry/fields_below_return.vva)
or [captured by a closure](../tests/conformance/loan_ancestry/fields_below_capture.vva).
Both loans keep the owner borrowed until their last use.
A [stored shared reference](../tests/conformance/loan_ancestry/fields_below_view_read.vva)
can be read beside a mutable sibling, including in an
[`iter_mut` loop](../tests/conformance/loan_ancestry/fields_below_view_loop.vva),
when the checker can exclude an alias with the borrowed storage.

Use `split_at_mut` to update both sides of a cut. The cut is relative to
the input slice, including when it starts partway through a larger buffer.
Each half can itself be split. See the [in-place partition](../tests/conformance/disjoint_loans/split_partition.vva)
and [recursive merge sort](../tests/conformance/disjoint_loans/split_merge_sort.vva).

```rust
let mut data = vec![10i64, 20, 30];
{
    let (left, right) = data.split_at_mut(1);
    left[0] += right[0];
    right[1] = left[0];
}
data.push(40);
```

For simultaneous updates at two dynamic indices, use `disjoint_mut`:

```rust
let mut balances = vec![50i64, 2];
{
    let (from, to) = balances.disjoint_mut(0usize, 1);
    *from -= 20;
    *to += 20;
}
balances.push(0);
```

The tuple itself is live separation evidence, bound to its collection and loan
lifetime. Changing index variables does not retarget the references. Lending
one result through an ordinary helper preserves its origin. A helper can also
return both newly split results through its ordinary lifetime signature:

```rust
fn split_pair_mut<'a>(values: &'a mut [i64], i: usize, j: usize)
    -> (&'a mut i64, &'a mut i64)
{
    values.disjoint_mut(i, j)
}
```

Two or more result references in tuple fields, struct fields or enum payloads
can select one exclusive input through their ordinary signature lifetimes.
This input may be a [field of a value passed by ownership](../tests/conformance/transport/carried_input.vva).
For example, a [consumed iterator](../tests/conformance/transport/consumed_cursor.vva)
can return separate references to parts of its remaining slice. Each result
keeps the [original owner borrowed](../tests/conformance/transport/reject_carried_owner.vva).
[Two eligible fields](../tests/conformance/transport/ambiguous_carried_input.vva)
do not identify a unique source, even when the body uses only one of them.
At most one result may be shared. Elided lifetimes follow the usual unique-input or
receiver rule. Free functions, inherent methods and
[trait methods](../tests/conformance/transport/trait_pair.vva) use the same
rule, including generic instances, [provided bodies](../tests/conformance/transport/trait_default.vva)
and authenticated source units. Each result is bounded by the input, without
claiming exact storage identity.

For example, a method with `fn parts(&mut self) -> (&usize, &mut usize)`
can return a shared field and a mutable sibling. The caller can read one to
update the other, even [through a trait object](../tests/conformance/transport/trait_mixed.vva).
The [shared result alone](../tests/conformance/transport/reject_trait_mixed_owner.vva)
still keeps the exclusive receiver borrow alive.

The independent checker proves the common owner and actual separation at every
normal return, using distinct field provenance or checked sibling partitions.
Only the checked interface exports that guarantee. Calls instantiate fresh
separation while retaining the actual argument's owner, parents and lifetime
permissions. The owner remains unavailable for overlapping access while either
result or a descendant is live. Forwarding, swapping the results, and separately
proved early returns preserve the guarantee. Joined alternatives remain
conservative when their correlation is unavailable.

The relation covers every reference leaf in one group, with at least two
that can occur together. If several inputs match, give the intended input
its own lifetime in the signature. Equal or out-of-bounds indices still
trap R0003 in the underlying operation on both engines. Element moves require
replacement with another owner; borrowing never creates an uninitialized slot.

Vec also provides `resize` (clones the fill value for all new slots but the
last), `resize_with`, `reverse`, `append`, `split_off`, `retain_mut`, `dedup`,
`dedup_by`, `dedup_by_key`, `extend`, `fill`, `first_mut`, `sort_by`, and the
`sort_unstable` family, which uses the same stable merge. As in Rust,
`dedup_by(|x, p| ..)` receives the later element first and removes it on `true`,
and both references are mutable, so `p` can absorb `x`
([cases](../tests/conformance/library_slice2/vec_dedup_by.vva)). `dedup_by_key`
computes both keys of each compared pair, the later element's first. Rust does
not document that count or order; it matches
[rustc 1.97](../tests/conformance/library_slice2/vec_dedup_key_calls.vva).
`drain(range)` and
`splice(range, items)` accept any usize `RangeBounds`, panic on an invalid range
before changing the vector, and yield the removed elements in order.
After reading the bounds, [the vector drops the range](../tests/conformance/library_slice5/vec_range_drop.vva)
before `splice` converts the replacement into an iterator or `extend_from_within` clones an element.
`drain` is eager: the vector has its final contents when it returns, and the iterator
owns the removed elements. Its result is `std::vec::Drain`, and `std::string::Drain` for
a String. As in Rust it [lends the owner until it ends](../tests/conformance/std_collections/drain_lends.vva),
[also when unused](../tests/conformance/std_collections/reject_drain_unused.vva).
References among the removed elements do not borrow the owner, so they
[may be kept](../tests/conformance/std_collections/drain_kept_views.vva) after that.
The splice iterator has an [exact length](../tests/conformance/library_impls/splice_fused.vva).
A [`FusedIterator` bound](../tests/conformance/library_impls/reject_splice_fused.vva) is refused.
`splice` borrows the vector until the returned iterator drops, and lends
[what its replacement borrows](../tests/conformance/std_collections/reject_splice_source.vva).
It drops any unread elements before polling a replacement callback, even when
the removed range is empty or exhausted ([case](../tests/conformance/library_slice5/splice_drop.vva)).
`collect` on it polls that callback when the collection
[drops its input](../tests/conformance/library_slice5/splice_collect.vva).
Items already stored in a Vec, array or shared slice can move at construction.
A destructor cannot store new borrowed origins in the vector, so a deferred
replacement producing borrowed elements can be refused. A bound with exactly
one structurally matching implementation fixes unresolved integer literals in
that implementation's trait arguments before numeric defaults, so `drain(..2)`
reads `2` as usize. Slices, Vec and arrays share
`split_at_checked`, `rchunks` (also from the back) and `splitn`, and Vec has
`extend_from_within`
([cases](../tests/conformance/library_slice5/slice_parts.vva)).
They also share `split`, `split_inclusive`, `rsplit`, `rsplitn` and
`rchunks_exact`
([cases](../tests/conformance/library_slice5/slice_groups.vva)). Chunks, windows,
splits and `chunk_by` run from both ends, and the ones of a fixed size have a
`len`. `chunks_mut`, `split_mut`, `split_inclusive_mut` and `chunk_by_mut` give
`&mut [T]` groups as [Iterators](../tests/conformance/group_loops/iterator.vva),
with the limits of [`iter_mut`](../tests/conformance/taken/); `chunks_mut` and `rchunks_mut`
also have `rev` and `len`. `chunks_exact_mut` has `len` and `into_remainder` but no `rev`
([cases](../tests/conformance/group_loops/sized_groups.vva)). A [partly consumed group iterator](../tests/conformance/group_loops/chunk_resume.vva)
starts a loop on the slice still held after earlier calls to `next` or `next_back`.
[Mutable splits and runs](../tests/conformance/library_slice5/mutable_group_hints.vva)
bound their remaining groups without calling the predicate. Only `split_mut`
can yield a final empty group. Consuming `chunk_by` or `chunk_by_mut` with
[`last`](../tests/conformance/library_slice5/chunk_by_last.vva) tests adjacent
pairs from the back. [`by_ref().last()`](../tests/conformance/library_slice5/chunk_by_borrowed_last.vva)
walks from the front and exhausts the iterator.
These [slice group iterators](../tests/conformance/library_slice4/groups_fused.vva)
implement `FusedIterator`. A [map followed by fuse](../tests/conformance/library_slice4/slice_group_fuse.vva)
keeps its captures after the first `None` until the iterator is dropped.
A `for` directly over one borrows each group in place, so such
[loops nest](../tests/conformance/group_loops/loops.vva). Views of a
slice as arrays (`as_chunks`, `first_chunk`, `array_windows`, `as_flattened`) are
not available: no IR operation changes a slice view into an array view.
Slices and Vec share `split_at`, `chunks`, `chunks_exact`,
`windows` and the `binary_search` family, which follows Rust 1.97's probe order,
so duplicates return the same index. `chunks_exact(size)` returns
[`ChunksExact`](../tests/conformance/library_slice4/chunks_exact_rest.vva), whose
`remainder()` is the tail that fills no chunk. In-place slice permutation (`swap`,
`reverse`, `rotate_left`, `swap_with_slice`, `sort`, `sort_by`, `sort_by_key` and
the unstable names) moves elements by exchanging slots, so it needs no `Clone`
([cases](../tests/conformance/library_slice5/slice_permute_owners.vva)).
`sort_by_cached_key` [drops the keys](../tests/conformance/library_slice5/cached_key_drops.vva)
in stable sorted order. [Slice equality](../tests/conformance/library_slice5/slice_comparisons.vva)
checks lengths first, then uses each pair's `!=` in order until a mismatch.
[Arrays of the same type](../tests/conformance/sequence_equality/array_calls.vva)
use the same element comparisons, including [nested arrays](../tests/conformance/sequence_equality/array_nested.vva).
[`starts_with` and `ends_with`](../tests/conformance/library_slice5/suffix_arguments.vva)
compare the pattern on the left. `strip_prefix` and `strip_suffix` put the
matching part of the receiver on the left.
`copy_within` (for `T: Copy`, with overlap), `clone_from_slice` and `swap_with_slice`
work on Vec, arrays and subslices and panic on the lengths and ranges that Rust
rejects ([cases](../tests/conformance/library_slice4/slice_moves.vva)).
`clone_from_slice` updates occupied elements in order with
[`Clone::clone_from`](../tests/conformance/library_slice5/clone_inherent.vva).
The same applies to [the occupied prefix of a slice's `clone_into`](../tests/conformance/conversion_traits/clone_tail.vva).
[`fill`](../tests/conformance/library_slice5/clone_reuse_copy.vva) updates all but
the last element this way and moves the supplied value into the last slot.
An empty destination drops that value.
Fixed arrays offer
`contains` and `iter` through their whole-array slice.
[Cases](../tests/conformance/library_slice2/).

`std::mem::swap(a, b)` exchanges two separate places in constant time, without a
clone or a drop, for every Copy type, shared views included, and every sized owner
that holds no references ([cases](../tests/conformance/mem_swap/)). A linear value is
refused with `E_OBLIGATION`; exchange two locals with `let t = a; a = b; b = t;`. An owner that
does hold references, such as `Vec<&T>`, is refused with `E_UNSUPPORTED`
([case](../tests/conformance/mem_swap/reject_views.vva)), as is `&mut T` itself.
Import the module: `use std::mem::swap;` is refused, as it is for `replace` and `drop`.

`Vec::swap(a, b)` exchanges two owners in constant time by passing one through
the last slot; an index at or past the length panics. `Vec::with_capacity(n)`
evaluates `n` and returns an empty vector, since capacity is only a hint here.
`String::with_capacity(n)` does the same, but panics above `isize::MAX`, as in Rust.
`Vec::swap_remove(index)` transfers the selected value to the caller and moves
the former last value into its slot, in constant time. `Vec::insert(index, value)`
preserves existing order and shifts the suffix using owned replacements, in
linear time. Both support affine elements without Copy, Clone or Default.
Removal requires index < len; insertion permits index == len. Invalid indices
panic before changing the vector. These are ordinary checked library methods
over pop, replace and push.

`Vec::remove(index)` preserves the order of the remaining elements. It
panics before mutation if the index is out of bounds. Like `swap_remove`,
it returns the element with its stored views intact. A [name in a recursive
record](../tests/conformance/container_views/recursive_vec_remove.vva)
can outlive the vector when the text it refers to lives long enough.
[Insertion and exchange](../tests/conformance/container_views/recursive_vec_permute.vva)
preserve those views too. The [referent must outlive the
view](../tests/conformance/container_views/reject_recursive_vec_remove.vva).

On [`Vec`](../tests/conformance/std_collections/reservation_hints.vva) and
[`String`](../tests/conformance/std_collections/string_reservation_hints.vva),
`reserve`, `reserve_exact` and `shrink_to_fit` are capacity hints.
Each requires exclusive access and preserves the contents.
Reservations panic if the requested total exceeds `isize::MAX` elements for
a vector or bytes for a string. The vector check uses the element count
regardless of element size. Hints leave the allocation unchanged. Growth
can still trap on allocation refusal.

Fixed arrays also implement by-value `IntoIterator`. Affine elements move;
Copy arrays retain ordinary copying. Fixed-array patterns such as
`let [first, .., last] = items;` move distinct slots without consuming the
unnamed elements. A named array retains its remaining owners until scope exit;
a temporary remainder is destroyed at the end of its statement. Early break
and return destroy every remaining iterator or array element exactly once.
Ordinary dynamic indexing still cannot move an affine element.

The library provides `impl<T, const N: usize> IntoIterator for [T; N]`.
This supersedes manual array implementations: another `IntoIterator` impl
for an overlapping array type is an `E_TRAIT` coherence error. Remove the
manual impl to use standard array iteration, or wrap the array in a nominal
type and implement custom iteration on that type.

`Vec::from_array([T; N])` consumes a fixed array into a Vec without requiring
Copy, Clone or Default. It is a producer expansion into checked constant-slot
reads and ordinary Vec pushes. Array iteration uses this conversion and the
existing owned iterator. Allocation uses the existing VecPush allocation/trap
path; a terminal allocation trap does not unwind owners. Conversion and partial cleanup currently emit code
proportional to the fixed length, and iteration uses heap storage; there is no
fixed-storage iterator ABI in this slice. Partial arrays cannot cross a function
boundary. [Slot rules and qualification](../tests/affine-arrays/README.md).

Cases: [dynamic pairs](../tests/conformance/disjoint_loans/dynamic_pair.vva),
[affine cleanup](../tests/conformance/disjoint_loans/affine_normal.vva),
[ranges](../tests/reference/range_views.vva), [UTF-8 trap](../tests/reference/text_boundary.vva),
[holder rejection](../tests/reference/holder_liveness.vva), [scope rewrite](../tests/reference/holder_scope.vva).

An output from a static input retains the corresponding input origin in
valvalia IR. Outputs that must come from the program image use Static result
contracts checked on each live leaf. A named shared output lifetime without a source input
is universal and also requires static origin. Inactive leaves satisfy that contract;
absence of active input leaves does not prove output absence. Ordinary dynamic
outputs may shorten static literals.
A static view may [stand beside a borrowed one](../tests/conformance/static_fields/result_parts.vva), as in
`Result<&str, &'static str>` or `Result<Self, &'static str>`: each leaf keeps its own origin. In a trait and its
implementations such a [mixed result](../tests/conformance/static_fields/reject_result_parts_trait.vva) is refused,
and so is one with a static view [behind a borrowed one](../tests/conformance/static_fields/reject_result_parts_behind.vva),
`Vec<&'a &'static str>`.

Fields, parameters and local bindings can require `&'static T`.

```rust
enum Fault { Expected(&'static str), Number }
fn need(s: &str, token: &'static str) -> Result<(), Fault> {
    if s.starts_with(token) { Ok(()) } else { Err(Fault::Expected(token)) }
}
```

A derived `Default` gives a `&'static str` field
[the empty literal](../tests/conformance/static_fields/default.vva).

Given `struct S { n: &'static str }`, a function can return `s.n` as
`&'static str` through either [`&S`](../tests/conformance/static_fields/borrowed_record_field.vva)
or [`&'static S`](../tests/conformance/static_fields/record_field.vva).
The latter also requires [the record itself](../tests/conformance/static_fields/reject_local_record.vva)
to live for `'static`. When the field has a
[shorter lifetime](../tests/conformance/static_fields/reject_record_field.vva),
reading it through `&S` cannot extend it to `'static`.

A record or enum field may supply a lifetime argument to another record
or enum, as in [`ins: Ins<'static>`](../tests/conformance/static_fields/field_argument.vva).
Each stored reference using that argument must be static. A
[second lifetime](../tests/conformance/static_fields/field_argument_pair.vva)
can still borrow local data. A mutable borrow of the inner record keeps
the static lifetime even when a branch
[only reads the selected record](../tests/conformance/static_fields/reject_field_argument_join.vva).
A [recursive field](../tests/conformance/static_fields/reject_field_argument_recursion.vva)
that exchanges lifetimes needs a distinct stored position for each promise.

A static reference can also occur inside a tuple, variant, array, box or
collection. For example, `Vec<(usize, &'static str)>` requires the second
component of each element to be static. The vector itself may be local.
A map can carry different promises for its keys and values. Empty collections
and inactive variants impose no requirement until a value enters that position.

Elaboration checks construction, assignments, direct and qualified calls,
method arguments and stores through mutable borrows. Every possible source
of the selected component must lead to image data, a checked static input
or a proved result. The checker follows the actual input loans independently.
The analysis considers all writers of a collection even after a removal.
A [static field of an iterator error](../tests/conformance/static_fields/iterator_error.vva)
can leave the loop through `?` even when an associated type hides the field.
A [borrowed sibling](../tests/conformance/static_fields/reject_iterator_error.vva)
still needs its own lifetime proof.
[Assignment through a mutable owner](../tests/conformance/static_fields/assignment_through_owner.vva)
checks the incoming reference, including [writes in a loop](../tests/conformance/static_fields/reject_slot_loop.vva).
A [local mutable borrow of the field](../tests/conformance/static_fields/slot_loans.vva)
can read or replace the stored reference. Each [replacement through a reborrow](../tests/conformance/static_fields/reject_slot_match.vva)
must also supply a static reference. The address must have a [single source](../tests/conformance/static_fields/reject_slot_join.vva)
and cannot [shorten the stored lifetime](../tests/conformance/static_fields/reject_slot_invariant.vva)
even when used only to read. Passing the [slot itself to a helper](../tests/conformance/static_fields/reject_slot_call.vva)
or storing it in a tuple remains unsupported.
A [local annotation](../tests/conformance/static_fields/locals.vva) checks the
initializer and every later write, including a [call through a mutable alias](../tests/conformance/static_fields/reject_local_alias.vva).
For a local `&'static [&'static str]`, the slice and its contents share the
same static requirement. Its [mutable address](../tests/conformance/static_fields/text_slot.vva)
must keep a single source across [branches](../tests/conformance/static_fields/reject_text_join.vva)
and [reassignments](../tests/conformance/static_fields/reject_text_reassign.vva).
Static aliases and independent promises behind another reference remain unsupported.
`&[]` of bytes is static data, as `b""` is.
[Static fields and calls](../tests/conformance/static_fields/).
Direct IR can express mixed per-leaf maps. [Static view](../tests/reference/static_view.vva).

### Sealed structs and enums

Use `sealed struct` or `sealed enum` to restrict construction, field and
variant inspection, and borrows into a representation to declared members.
For `T`, members include inherent methods, trait implementations for `T` in
its defining unit, and bodies generated by its derives. Lexically nested
closures inherit the enclosing body's membership. Free functions can forward
to those methods, including from the same module. Any caller can hold, borrow
or transfer the whole value and call members it can name. `linear struct`
applies the same rule automatically.

`sealed(U) struct T` also admits the implementation and derive bodies for
the nominal type `U` in the same unit. The grant goes from `T` to `U`'s
definitions. Opening `U` from a method of `T` needs its own grant when
`U` is sealed. The IR checker checks each representation operation against
the definition executing it.

Field visibility continues to govern source modules. For sealed nominals
with only lifetime parameters or no parameters, the defining unit supplies
nongeneric derive bodies through its checked interface. A client cannot open
a sealed representation by specializing a derive locally.
A struct with only lifetime parameters, such as a reader over `&'a [u8]`,
can keep borrowed data and a cursor behind ordinary owner methods.
Within the defining unit, a generic sealed struct can use any supported
layout. An operation that opens its representation in a dependent unit
requires an authenticated package.
For a sealed struct with one owned type parameter, an owner operation can
return a reference into its receiver. For example, `Stack<T>` can keep a
private `Vec<T>` and expose `peek(&self) -> Option<&T>`. The stack stays
borrowed until the caller's last use of the returned element.

A sealed family can store two owned parameters in private fields in their
declaration order. For example, `Duo<A, B>` can call a private
`fn pair<A, B>(a: A, b: B) -> (B, A)`. A one-parameter operation can call a
private `fn max_of<T: Ord>(a: T, b: T) -> T` whose body uses `a.cmp(&b)`.
For authenticated units, the checker proves the selected comparison for
integer operands or fieldless Copy enums with at most three variants.
[Checked generic families](units.md#checked-generic-families)

### Mutable sealed invariants

A sealed type can implement `std::marker::Invariant`. Its shared `holds`
method returns a Boolean literal or a typed comparison of integer literals,
initialized Copy integer fields, immutable slice lengths, and the lengths of
vectors that it owns in a field (`self.text.len()`).

```rust
use std::marker::Invariant;

sealed struct Percent { value: usize }

impl Invariant for Percent {
    fn holds(&self) -> bool { self.value <= 100usize }
}
```

The predicate must hold after construction, before an operation exposes the
owner to an observer, and when a mutator returns normally. A `static`
initializer that breaks it produces `E_CONTRACT`. A method can
temporarily violate it while it has exclusive access. Before a boundary,
the checker proves the current predicate or requires a runtime guard. A
known violation produces `E_CONTRACT`. An unknown predicate can trap with
`R0009` at the boundary. A method
can lend out a part that the predicate never reads, once every part that it does read
has its final value. An exclusive loan of a part
that it does read may be used locally, also by a call, but may not leave the
method: the owner could no longer be checked, which produces `E_CONTRACT`. An
element such as `all[i]` is checked before `i` changes, so an update of it that
takes several statements needs `let p = &mut all[i]`. A vector whose length the
predicate reads counts as read in whole: a method that
[changes it](../tests/conformance/invariants/vector_cursor.vva), or lends one of
its elements exclusively, is checked where it ends, and
[cannot return that loan](../tests/conformance/invariants/vector_element_returned.vva),
unless the predicate then
[holds for every length](../tests/conformance/invariants/vector_any_length_loan.vva).
A whole owner can be replaced,
by value or [through a reference](../tests/conformance/invariants/taken_replaced_loan.vva)
(`*self = value`), or dropped without a check of the old value, unless a destructor
would see it. The new value is checked like any other constructed owner.

The ordinary [external view write rules](#ownership-storage-and-views) still govern
which assignments are admissible. The rule uses the standard trait's
declaration identity. An unrelated trait with the same name has ordinary
trait behavior.

See [checked placement](ir.md#mutable-sealed-invariants) and the
[conformance cases](../tests/conformance/invariants).

### Linear values and normal-return obligations

<a id="standalone-must-consume-obligations-d5-prototype"></a>

```rust
linear struct Pending { request: Box<i64> }
impl Pending {
    fn settle(self) -> i64 {
        let request = self.request;
        *request
    }
}
```

Move a linear value to another local, return it, or transfer it to a direct
call. On every normal exit the owner must transfer each complete token or
explicitly extract its sole payload. A non-Copy field move or a
[by-value destructuring binding](../tests/conformance/linear_loans/destructure_payload.vva)
extracts the payload as a whole, including when every bound field is Copy.
[Borrowing or ignoring the fields](../tests/conformance/linear_loans/inspect_before_extract.vva)
leaves the token live, as does an ordinary scalar field read. Dropping a live token or
replacing its attached payload raises `E_OBLIGATION`. An extracted shell can
be destroyed.

Sealed structs, tuples, fixed arrays and affine enums can carry linear owners.
[`std::mem::replace`](../tests/conformance/linear_loans/enum_exchange.vva)
can exchange a whole such enum without views, including the exchanges in
`Option::take` and `Option::replace`. Both the
[old](../tests/conformance/linear_loans/enum_exchange_lost.vva) and the
[new](../tests/conformance/linear_loans/enum_exchange_live.vva) contents
must be settled. The [empty slot](../tests/conformance/linear_loans/enum_take_cleanup.vva)
after a direct `Option::take` can be dropped.
A by-value [loop over an array or vector](../tests/conformance/linear_loans/ordered_loop.vva)
transfers each element in source order. Each path through the body must
settle or transfer that element. An early exit such as
[`break`](../tests/conformance/linear_loans/unfinished_loop.vva) cannot discard
the remaining elements. The loop builds a reversed vector and pops from it
until it sees `None`. This may allocate storage for the whole sequence.
`Vec<T>`
transfers them with `push` and `pop`. A vector can be dropped after `Vec::new()`
or after control flow observes `None` from a pop of that exact local vector,
as in `while let Some(ticket) = queue.pop() { settle(ticket); }`.
A pattern that skips a single variant without such a value, as `Some(ticket)` skips `None`,
[leaves nothing to settle](../tests/conformance/linear_loans/let_else_empty.vva), whatever gave the value.
[Destructuring the payload](../tests/conformance/linear_loans/pop_product.vva)
also works when its fields only bind or ignore values. A pattern like
`Some((ticket, true))` can fail on a nonempty pop, so leaving the loop
does not prove emptiness or discharge a skipped ticket. Mutation
invalidates the emptiness evidence, and a join requires evidence on every
incoming edge. The supported vector operations are construction, length,
[`is_empty`](../tests/conformance/linear_loans/query_empty.vva), push and pop.
Inspecting the length [cannot discharge a live element](../tests/conformance/linear_loans/query_live.vva). Owning indirection such as `Box`, custom `Drop`, and dynamic
erasure lie outside this fragment.

`?Drop` on a named type parameter admits an actual with a linear obligation.
The generic body must conserve the opaque parameter at its definition,
including when the function is unused or later instantiated with a Copy
actual. A sealed `Pair<T: ?Drop>` can store two private fields of type `T`
and expose closed `pack`, `swap`, `identity` and `unpack` operations. The
generic body can transfer either owner, and `unpack` can return both in
`(T, T)`. It cannot create, drop, clone or call an undeclared sink with either
owner. [Authenticated package contract](units.md#checked-generic-families)

The payload must be private to the defining module. `pub(self)` and a
visibility path resolving to that module are allowed. Sibling and descendant
modules may pass the whole token to a provider function, but only the defining
module may access its field. This also applies to tuple patterns. A token can be
lent with `&` or `&mut` to direct function calls, and the borrower can lend
it on. The token stays with its owner, who still has to consume it:

```rust
linear struct Change { state: State }
impl Change {
    fn write(&mut self, n: i64) { self.state.log.push(n); self.state.size += n; }
    fn commit(self) -> i64 { let state = self.state; state.size }
}
fn work(change: &mut Change) { change.write(1i64); change.write(2i64); }
```

A borrower can read the payload and change its parts: assign a field, push to
and pop from a `Vec`, insert into a map, or pass a loan of a part to a helper
that does so. It cannot move, replace or drop the payload itself, here
`self.state`, or return an exclusive reference into it. It can return a shared
one, as in `fn name(&self) -> &str { self.state.name.as_str() }`, if what it
refers to holds no linear value and no other reference and is not a `dyn`. So a
`Vec<&str>` of such views can be read by a loop or an index, but `first()` and
`sort()` on it are refused with the same message. While a view lives, the owner
cannot be consumed or changed, also not by a method that
[establishes a sealed invariant again](../tests/conformance/linear_loans/view_sealed_invariant_held.vva). When the payload is a `Vec`,
`push` and `pop` change parts of it and `self.entries = Vec::new()` replaces
it. A part can be replaced but not moved out without a replacement, as behind
any other loan. The checker follows the loan through helpers, branches and views whose
exact element it does not know. The loan of a token can only be a local or a
parameter; it cannot be returned, stored in a value or captured by a closure.
The payload type cannot
contain `Cell` or `RefCell` at any depth in its declared type graph because
a shared reference to that storage can replace its contents. The same graph
may not contain a trait object such as `Box<dyn Store>`: the concrete type
behind a shared method could hold a cell. Other types in the program may
use cells and trait objects.

One branch may extract a token's payload while the other passes the whole
token to a settlement function. Cleanup sees an empty shell on the first
path and no local on the second. The same rule lets one branch move
[both tickets separately](../tests/conformance/linear_loans/join_pair.vva)
and the other transfer the pair intact. Leaving
[one ticket behind](../tests/conformance/linear_loans/join_partial.vva)
still raises `E_OBLIGATION`. Both branches may also
[transfer the whole token](../tests/fixtures/cancel-delivery/branch_settlement.vva).

Cancellation uses ordinary authored control flow. The type rules require each
token to reach a discharging operation. The provider's compensation law
separately determines whether that operation rolled back the recipient.
Traps, including panic, retain the language's existing no-unwind behavior and
are outside this normal-exit obligation. No scheduler or suspension guarantee
is added. See the two-recipient pipe specimen and runtime-sized vector specimen in
[tests/fixtures/cancel-delivery](../tests/fixtures/cancel-delivery) and run
`bash tools/cancel-delivery-test.sh` and `bash tools/linear-sealed-test.sh`
after bootstrap.

### Returning a particular owner

A free function or inherent method can promise where each returned owner
came from. Write one `#[returns_owner(result_path, input_path)]` per owner.
For example, this operation must return the original two tickets in reverse
order, even when their codes are equal.

```rust
linear struct Ticket { code: i32 }

#[returns_owner(result.0, pair.1)]
#[returns_owner(result.1, pair.0)]
fn flip(pair: (Ticket, Ticket)) -> (Ticket, Ticket) {
    (pair.1, pair.0)
}
```

Use field names and tuple positions. Cover every linear owner in the input
and result products once. A transfer can move whole subtrees, construct
products and call other functions with checked maps. Spending a ticket and
constructing another with its code breaks the promise. A missing, ambiguous
or unsupported transfer fails with `E_OWNER_ORIGIN`.

A single sealed move-only receiver without linear contents can also
return a sealed move-only record as the owner. For example, [a consuming method](../tests/conformance/transport/owner_take.vva)
declares `#[returns_owner(result, self.data.Full.0)]`. On normal return the
caller receives the original payload of the `Full` variant of `self.data`.
The slot may be empty and the method may trap. This says nothing about
construction of the receiver or the order of cleanup.

A constructor of a sealed move-only record without linear contents can
promise where it put each move-only argument. For example, the
[Frame constructor](../tests/conformance/transport/owner_take.vva) declares

```rust
#[supplies(result.key.log, k)]
#[supplies(result.data.Full.0.log, d)]
#[supplies(result.tail.Full.0.log, t)]
```

On normal return both slots hold `Full`. The first payload field of
`data` contains a Piece whose log came from `d`. Swapping the handles
`d` and `t` breaks the promise even when both write to the same stream.
Name every move-only argument once, as a whole, at a distinct nonempty
result path of the same type. Omit Copy arguments. This describes the
frame at construction. Later operations can change it.

When the result itself is an enum, name the variant that carries the
owner. This [method](../tests/conformance/transport/owner_join.vva) must
return the original ticket whenever it returns `Err`.

```rust
#[returns_owner(result.Err.0, self.ticket)]
fn test(self) -> Result<bool, Ticket> {
    let ticket = self.ticket;
    match self.item {
        None => Err(ticket),
        Some(n) => Ok(ticket.spend() == n),
    }
}
```

The result enum must have exactly one linear field across all its
variants, a direct linear struct. Its origin must be a whole input
or a struct field path. A parameter of the result type is excluded.
The checker follows early returns and whole results joined after a
match. On an `Ok` path the ordinary rules still require the ticket to
be spent or transferred. The declaration says nothing about whether the
item was available or how many times a predicate ran.

The [checked map](ir.md#returned-owners) travels with the direct function
signature. View parameters and results, indirect calls and general control
flow remain outside these rules.

## Inference, generics and traits

**Where a type comes from.** The type of a local or a closure parameter can come from any place in the
body, also from one after its first use. Rust wants it known before a method, field or index needs it, and refuses
[a closure that only its call gives a type](../tests/conformance/closure_values/typed_by_later_call.vva) or
[a loop over a vector whose first `push` follows](../tests/conformance/pass/element_typed_by_later_push.vva).
A type that no place fixes is an error here as well.

**Default type arguments.** Named structs, enums, type aliases, and traits may give
trailing type parameters defaults, including earlier parameter references:
`struct Pair<T = i64, U = T> { left: T, right: U }`. Omitted arguments expand in
the declaration's scope before type interning, alias normalization, inference,
coherence, and implementation selection. `Pair`, `Pair<i64>`, and
`Pair<i64, i64>` therefore have one application identity. A caller's unrelated
parameter with the same spelling cannot replace a declared default.
Concrete nominal defaults check their well-formedness and concrete input bounds
even on unused declarations. A default or bound depending on another parameter
retains its obligations at each actual application; `struct Pair<T, U: Copy = T>`
does not imply `T: Copy`, and omitting `U` still requires that concrete argument
to satisfy `Copy`. Self/forward parameter references, nontrailing defaults, and recursive expansion through
nominal defaults or aliases are located errors; explicit arguments that break
an omission cycle remain finite. The source AST retains each written default
for signatures, references, and checked edits. Generated implementation binders
clear those defaults, and strict Default/Debug origin validation rejects copied
default metadata on those binders. Nested declarative macros retain captured
default types and the distinction between caller names and `$crate` paths;
authenticated replay includes the exact default TypeIds. Generated declarations
keep generated query origins and refuse source-projection edits. Authored
defaults remain editable, and changing a macro's captured default invalidates
its derived epoch. Struct/enum/alias parameter renames use exact declaration
scope references and refuse capture. This is frontend substitution into the
existing checked types and calls; the independent IR checker is unchanged.
On structs and enums, type defaults may follow const usize parameters and refer
to them: `struct DefaultArray<const N: usize, T = [u8; N]> { value: T }`.
Authored and macro-generated declarations use the same substitution rules.
Default syntax on functions, implementations, or associated families,
const/lifetime defaults, and named defaults combined with lifetime binders or
nonparameter where predicates on structs, enums or aliases remain explicit
`E_UNSUPPORTED` boundaries.
Dependent defaults that require deferred nested well-formedness and bounded or
unsized alias defaults also retain located `E_UNSUPPORTED` boundaries.
[Default argument cases](../tests/conformance/pass/type_defaults_nominal.vva).

Definition checking solves structural constraints over lexical binding/expression identities using rigid generic parameters and declared assumptions; specialization uses the checked plan.
Assignments/returns, signatures, composite literals, fields, aliases, projections and scalar patterns check. Expected types flow inward. Equality assertions constrain both operands just as
`==` and `!=` do, including generic arguments such as `Some(4)` compared with an
`Option<u32>`. Unsuffixed integers default after known constraints propagate.
When an `if` expression is expected to give a slice reference, each branch
[converts separately](../tests/conformance/value_slice/branches.vva). For example,
a parameter of type `&[u8]` accepts [byte strings of different lengths](../tests/diagnostics/conditional_byte_slices.vva).
If a local infers its type from two borrowed arrays, their [lengths must agree](../tests/conformance/value_slice/reject_branch_length.vva).
A later `insert("key".to_string())` supplies the element type of
[`BTreeSet::new()`](../tests/diagnostics/set_constructor_inference.vva).
An empty `vec![]`, `Vec::new()` or `Vec::with_capacity(n)` also takes a
[reference element](../tests/conformance/late_vectors/) from a later use.
A later [`Some` assignment](../tests/diagnostics/option_constructor_inference.vva)
can do the same for `None`.
`min`, `max` and `clamp` type a [closure result](../tests/conformance/scalar_order/). On a reference to a value
with `Ord` they [give a reference](../tests/conformance/scalar_order/reference_order.vva) and
[take one](../tests/conformance/scalar_order/reject_reference_argument.vva), as in Rust: `(*a).max(5)` compares the value.
Complete Rust inference is not promised. [Inference case](../tests/reference/inference.vva).

A solved type is not a coercion site: Some(r), inferred generic fields and identity(r) move unconstrained mutable r; reuse is E_MOVE.
Explicit Option<&mut T>, view-field or result expectations can authorize a reborrow, and so does a parameter written
`&mut T`, in a [method](../tests/conformance/library_slice3/method_argument_reborrow.vva) as in a function.
Pass &mut *argument repeatedly to a parameter written `T`. Aliases/nesting preserve this distinction.

Traits specify methods/associated types; implementations must be unique. Signatures, prerequisites, supertraits and instantiated arguments check. A call owes the bounds that the trait gives its method, also [where the implementation leaves them out](../tests/conformance/trait_resolution/promised_bounds.vva). A derived or written implementation of `Copy`, `Clone`, `PartialEq`, `Eq`, `PartialOrd` or `Ord` meets such a bound under its own conditions ([derived](../tests/conformance/trait_resolution/derived_supertrait.vva), [written](../tests/conformance/trait_resolution/written_supertrait.vva)). A bound of `Send` or `Sync` on a struct or enum [follows from its fields](../tests/conformance/trait_resolution/automatic_supertrait.vva), also when the type is recursive. A function pointer or `dyn` field does not check there.
An inherent implementation belongs to the nominal type's defining crate. Any
module of that crate can add inherent members, including through a type alias
that resolves to the same nominal type. Primitive and structural receivers have
only intrinsic inherent members. Authored inherent impls for these receivers,
foreign nominal types or intrinsic `Vec` and `Box` receive `E_TRAIT` at the impl
header.

**Positional trait type arguments.** Declared source traits can bind named type
parameters, as in `trait Parser<Input> { type Output; }`. Bounds, implementations,
qualified members, inherited contracts, associated equalities, and opaque
`impl Trait` results preserve the complete application. `Parser<u8>` and
`Parser<bool>` are distinct witnesses even for the same receiver. A blanket
implementation can bind a parameter through the trait argument as well as through
its receiver. Trait type parameters check their declared bounds and implicit
`Sized` requirement; `?Sized` permits an explicitly unsized argument.

Trait defaults may refer to the receiver as `Self` and to earlier
type parameters, as in `trait Blend<Rhs = Self, Pair = (Rhs, i64)> { }`.
Bounds, impl headers, and qualified paths fill omissions in the trait
declaration's scope using the actual receiver and preceding arguments.
For a receiver `T`, `T: Blend` and `T: Blend<T, (T, i64)>` establish the same
application, also [where an implementation or a supertrait asks for it](../tests/conformance/operator_traits/default_argument_bounds.vva). Defaults that introduce a written region require a source
region recipe and receive `E_UNSUPPORTED`.
[Trait default case](../tests/conformance/operator_traits/trait_defaults.vva).

Generic bodies are checked with rigid argument identities, including unused
bodies. Sibling associated equalities refine applied arguments independently of
parameter order; the corresponding proof identity is updated before use. A recorded method keeps a source substitution recipe for its applied
trait, so specialization cannot replace that evidence with a different argument
or a same-spelled inherent method. Provided bodies substitute trait parameters
independently from implementation parameters. Supertrait cycles and recursively
expanding proof arguments are refused without a search-depth threshold.
An implementation that does not override a provided method still supplies it to
method calls on a concrete receiver: with `impl Locate for Left {}`, `left.index()`
uses the same witness and provided body as `<Left as Locate>::index(&left)`,
including inside generic bodies. The trait must be in scope, inherent methods
keep precedence, the implementation's prerequisites are checked, and two traits
providing the same method name are ambiguous (`E_TRAIT`).
[Cases](../tests/conformance/trait_resolution/).
An implementation parameter can also be inferred from an exact prerequisite's
associated equality, as in `P: Parser<I, Output = O, Error = E>`. The receiver and
trait arguments must be known before that prerequisite is proved and its
associated values constrain `O` or `E`. Callable and equality constraints reach
a fixed point; every completed implementation still checks all prerequisites,
equalities and where predicates. These equations neither choose between
ambiguous implementations nor invert an associated family to guess its inputs.
Inherited associated signature normalization does not publish equations from an
implementation with inline lifetime bounds: region-erased signature terms cannot
prove those premises.
Declared method signatures on rigid parameters also propagate their result
types into subsequent closure captures. A concrete specialization cannot supply
a missing declaration-time method contract.
Unsized reference coercions wait for unresolved producers through match/block result
constraints; a borrowed-slice parameter does not choose an unsized owned local.
This also retains the declared `Option<String>` result through `as_ref().is_some_and()`
on a generic trait receiver, and the owned `String` element of a Vec loop before
its later `&str` argument coercion. The original diagnostic bodies now have
positive [closure-context](../tests/conformance/pass/generic_option_closure_context.vva)
and [loop-element](../tests/conformance/pass/vec_loop_element_inference.vva) witnesses.
[Prerequisite witness case](../tests/conformance/pass/trait_equality_witness.vva).
Trait const parameters remain a separate located source boundary, and
[trait lifetimes](#traits-for-borrowed-types) select nothing. A [bare slice argument](../tests/conformance/pass/positional_trait_slice.vva)
introduces no lifetime of its own. Its element still needs the usual region checks.
Written reference arguments, arguments through
lifetime-parameterized nominal types/aliases, and projections that normalize to
views require a region-aware witness identity and are refused. The existing
region-erased IR type identity cannot prove that two written lifetimes denote the
same trait argument. Ordinary type parameters can still carry borrowed values
through uniformly generic implementations; no lifetime-specific witness is inferred. [Positional trait cases](../tests/conformance/pass/positional_trait_identity.vva).
Concrete method arguments and result context can also determine implementation
parameters absent from the receiver, such as `Input` in a tuple parser's
`Parser<Input>` prerequisites. Definition inference retains those equations with
the exact expression, implementation, and method identities; selection proves
every completed prerequisite before using the candidate. Unresolved or competing
candidates do not become witnesses. The completed application supplies no new
argument coercion site: an inferred mutable-reference argument still moves unless
the source establishes a reborrow. Checked specialization, references, and method
renames retain the same application. [Tuple dispatch](../tests/conformance/pass/positional_method_tuple.vva).
Recorded concrete applications also retain method-local type arguments fixed by
result or chained-call context, such as `parse`'s `T` in `text.parse().ok()`.
Final instantiation checks the method's written bounds. An unresolved method-local
argument may still be inferred from its value expression without discarding an
already complete implementation application. [Result context](../tests/conformance/pass/method_result_arguments_chain.vva).

**Generic associated types.** A declared family such as `Mode::Output<T>`
keeps its receiver, complete trait application, member, and ordered family
arguments through definition checking, inference and method replay. Qualified
`<M as Mode>::Output<T>` and unambiguous `M::Output<T>` resolve the same family.
A concrete implementation normalizes its RHS under separate implementation and
family binders; no family operation or assumed witness enters checked IR.
The type-parameter form supports methods, aliases, nested associated owners,
parameter bounds and result bounds, including nom-style `OutputMode`/`Mode`
selection. Family results are implicitly Sized; a named parameter may use
`?Sized`. Equal family outputs never infer equal receivers or arguments.

Every implementation family is checked with rigid parameters even when unused.
Its written bounds must establish the declared parameter contract and may not
strengthen it. Its RHS and result bounds must follow from those written bounds;
omitting a declared input bound is rejected even when the RHS does not need it. Missing
members, different arities, contradictory result bounds, transparent cycles and
expanding family queries are refused with source locations. Checked queries
retain family applications and binder identities; member/binder renames and
body transactions recheck those obligations. Unproven family reference sites
remain explicit and block member renames; family binder renames reject capture
inside their associated declaration.

Family lifetime/const binders, type-outlives bounds, family defaults, predicates on nonparameter
where targets, written reference/lifetime-bearing arguments and lifetime-bearing
RHS definitions remain located source boundaries. A named type parameter can
carry a borrowed actual uniformly, as for positional trait applications; written
region-specific family identity needs a separate region contract.
Family input bounds currently require well-formed trait arguments at declaration
time. A declaration whose input contracts rely on Rust's deferred well-formedness
is refused with `E_UNSUPPORTED`; its conditions are never silently discarded.
[Mode family case](../tests/conformance/pass/gat_mode.vva) and
[Parser mode case](../tests/conformance/pass/gat_parser_modes.vva).
The [delegated parser case](../tests/conformance/pass/gat_delegated_parser.vva)
combines exact `OutputM`/`PResult` projections with a handwritten tuple parser,
including emitting, discarding and error propagation through `?`.

Send/Sync/Data derive structurally; Data excludes capabilities. Expanding generic-instantiation SCCs reject, including alias paths.
Method calls lower to concrete function calls; trait spelling alone grants no builtin semantics.
Associated constructor lookup retains compatible inherent declarations. A written
reference parameter cannot accept a definitely owned argument, so that candidate
does not hide an applicable ordinary trait constructor. If no alternative survives,
the inherent candidate remains available to report the ordinary argument mismatch.
Unknown argument types retain contextual inference. Different applications of one trait may use known
argument types to disambiguate; different trait families remain ambiguous.
These filters inspect types without evaluating arguments or adding reborrows.

**Sized bounds and borrowed unsized values.** Named type parameters require the
builtin `Sized` bound by default. `T: ?Sized` removes that default; the equivalent
`where T: ?Sized` form and additional ordinary bounds are supported. A parameter
can still establish sizedness through an explicit `Sized`, `Clone` or `Copy`
bound. Trait `Self` does not have an implicit `Sized` requirement, so `trait Step: Near {}` is refused
where `Near<Other = Self>` needs a sized argument, [also in a trait without members](../tests/conformance/trait_resolution/reject_empty_trait_default.vva);
write `trait Step: Sized + Near {}`. `Add` and the other operator traits are no exception. Plain associated
types retain theirs unless declared with `type Target: ?Sized`; that declaration
also permits a borrowed projection without inventing a sized result.

Borrowed `str`, slices and generic `&T`/`&mut T` values can pass through relaxed
parameters. Nominal view aggregates may contain references to such parameters:
`struct View<'a, T: ?Sized> { value: &'a T }` has sized storage. Definition
checking keeps the relaxed source contract even if a later caller chooses a
sized concrete type. The verifier's private stand-in layout supplies no
sizedness evidence. Ordinary calls, implementation prerequisites and method
signature comparison check implicit and explicit requirements; an implementation
method cannot strengthen a declared relaxed parameter to require `Sized`.

Executable parameters, results and locals require sized storage. Array and slice
elements, tuple fields and nominal fields also require a proven `Sized` type,
including in unused nominal declarations, abstract signature components and
implementation definitions. So do the inputs of a callable bound: `F: FnMut(Self)`
needs `Self: Sized` on [the method or the trait](../tests/conformance/trait_resolution/sized_callable_inputs.vva). An abstract trait signature may name `Self` by
value; an executable body must establish the storage requirement. Associated
equalities retain their ordinary contract meaning: they do not fabricate a
concrete implementation or grant a named relaxed right-hand parameter an
additional `Sized` assumption. Concrete associated definitions must satisfy the
associated declaration's implicit or explicit bounds. An explicitly relaxed
associated type gains no implicit `Sized` premise. Implementations of inherited
methods substitute associated definitions from the exact supertrait application
only after independently proving the selected implementation's generic bounds
and where predicates. A parent-trait membership assumption alone does not
establish a particular implementation's associated equations.
Normalization preserves the selected implementation's authored return lifetimes
and ordinary IR origin checking. Full Rust equality of projected result lifetime
signatures is not imposed: existing direct associated-result extensions remain,
and inherited results still retain their actual receiver or input loans.

A declaration may combine `T: ?Sized` with `const N: usize`. Const values carry
no `Sized` obligation; `[T; N]` still requires a sized element even when a later
caller chooses zero. Associated array equalities retain the distinction between
independent named counts.

This support uses existing borrowed representations. Unsized tuple and nominal tails,
owned unsized parameters/results/locals, and `Vec<T>` with an unproven sized
element remain located refusals. `Box<T>` admits `T: ?Sized` for a trait object;
an instance that boxes text, a slice or a function is refused. Existing restrictions on heap-stored
views still apply. Relaxation is limited to named type parameters and plain
trait associated types. Associated families, explicit `Self` or concrete-target
relaxation, and relaxed anonymous `impl Trait` bounds remain unsupported. Only the resolved builtin
`Sized` may be relaxed: a same-spelled user trait supplies no marker authority.
Duplicate relaxations and explicit implementations of builtin `Sized` reject.
Coherence may separate an implicitly sized blanket implementation from a
definitely unsized primitive `str` or slice implementation. Arbitrary missing
trait bounds do not prove disjointness, and a user type named `str` remains a
separate nominal identity.

Queries preserve written relaxed bounds and their ordinary trait references.
Checked renames and bound replacements revalidate existing callers; rejected
changes leave the admitted source intact. Header changes invalidate frontend
checkpoints, while unchanged authenticated images remain reusable.
[Borrowed unsized cases](../tests/conformance/pass/maybe_sized_borrowed_str.vva),
[view aggregates](../tests/conformance/pass/maybe_sized_nominal_view.vva),
[mixed const and relaxed parameters](../tests/conformance/pass/maybe_sized_const_borrowed.vva),
[meaning, edits and cache checks](../tools/maybe-sized-test.sh).

Associated equations key on receiver variable, resolved declaring trait, its positional type arguments and member, including inherited members; different trait applications remain distinct.
In the fields of a struct or enum, `Q::Item` is [the associated type](../tests/conformance/trait_resolution/field_member_type.vva) by the bound of its parameter `Q`.
This bound also determines the type of [numbers used in field assignments](../tests/conformance/trait_resolution/field_member_numbers.vva)
and [closure results inferred from field reads](../tests/conformance/trait_resolution/field_member_closure.vva).
Equality bindings such as `Source<Item = i64>` work in generic parameter bounds, parameter where clauses, supertraits and associated-type bounds.
Nested binding values, repeated equal constraints and sibling generic parameters are supported.
An equality can settle [a supertrait's argument](../tests/conformance/trait_resolution/supertrait_settled_argument.vva): with
`trait Child: Parent<Self::Item, Out = X>`, the bound `T: Child<Item = usize>` gives `T: Parent<usize, Out = X>`.
Cycles consisting only of unresolved projection dependencies are refused; finite relationships such as `A::Next = B, B::Next = A` are supported.
A bound such as `T: Add<Output = T>` tells nothing about `T` in a call: [the arguments do](../tests/conformance/trait_resolution/bound_to_itself.vva).
A method body can use its implementation's associated type definition as context for
[nested expressions](../tests/conformance/self_item/iterator_context.vva).
[Different applications of the same trait](../tests/conformance/self_item/implementation_context.vva)
supply their own types. A [mismatched field](../tests/conformance/self_item/reject_implementation_context.vva)
is rejected in the body.
Definitions retain equality before generic-body checking; every concrete instance checks the implementation's actual associated type.
Implementation prerequisites and trait-method signatures retain that constraint.
Generic parameter bounds and projected-target `where` bounds establish their
ordinary trait identities and collect sibling equality equations before resolving
right-hand sides. Reordering those written constraints does not change their
meaning. Targets that normalize to concrete types must satisfy their full bounds.
Once the receiver head or a numeric literal class is known, a unique compatible
implementation constrains the receiver, positional arguments and associated
types in either direction. Competing headers wait for more context. An
unconstrained result type cannot be inferred by enumerating implementations.
The ordinary trait proof still checks every prerequisite.
[Argument inference](../tests/conformance/trait_resolution/predicate_arguments.vva),
[competing arguments](../tests/conformance/trait_resolution/reject_predicate_ambiguous.vva),
[unknown receiver](../tests/conformance/trait_resolution/reject_unknown_self.vva).
Explicit arguments on an [owner or method](../tests/conformance/trait_resolution/owner_method_arguments.vva)
constrain that declaration's parameters in source order.
A call can use [`_` for a type argument](../tests/conformance/pass/type_argument_inference.vva)
when the arguments or result determine the type. An explicit
[const argument](../tests/conformance/fail/const_generic_argument_infer_boundary.vva)
still requires a value. Omit the argument list to infer a dimension from an array.
Associated callable inputs can use declared trait evidence regardless of generic parameter order. Missing/ambiguous/incompatible bounds reject.
Projections require checked child witnesses, and pending/cyclic nonstructural goals are not proofs.
Conflicting, unknown, ambiguous or incompatible member bindings reject at the binding. Equalities on ordinary types or implementation trait headers reject.
Positional arguments can precede equality bindings, as in `Parser<u8, Output = i64>`; the equality belongs to that exact applied trait. Generic associated types retain their existing limits.
In a generic parameter bound or a `where` clause, a [member bound](../tests/conformance/pass/member_bounds.vva)
such as `I: Iterator<Item: Into<u64> + Copy>` means `I: Iterator` and
`<I as Iterator>::Item: Into<u64> + Copy`. This keeps the declaring trait and
its arguments in the projection. Each bound adds a requirement, including
[when an equality fixes the member](../tests/conformance/fail/member_bound_repeated.vva).
Equalities lower to ordinary concrete types/calls with no new checked-IR operation or checker authority.
Queries retain binding syntax and resolved member references; checked function changes preserve constraints. [Equality cases](../tests/conformance/pass/associated_equality.vva).

**Inherited Self associated types.** Within a trait or its implementation,
`Self::Item` retains the current trait's own associated declaration when one
exists. Otherwise it denotes `<Self as Parent>::Item` only when the enclosing
trait's supertrait closure has one distinct applied declaring owner. The closure
includes both `trait Child: Parent` and trait-level `where Self: Parent`,
which declare the same supertrait. A diamond reaching the same applied parent twice is unambiguous;
different owners or different applications remain ambiguous even when their
concrete associated results happen to be equal. Unknown members and ambiguous
members produce located `E_TRAIT` refusals, without selecting an unrelated
implemented trait.

The rule applies to trait and implementation method signatures, default and
implementation bodies, and where predicates. An implementation's where predicate
may also name a bounded parameter's member, as in
`impl<T: Keyed> Extension for T where T::Key: Ord`. It preserves positional trait
arguments, supported associated-family arguments and borrowed unsized results.
In [either written order](../tests/conformance/trait_resolution/supertrait_member_argument.vva), a supertrait argument may refer to another inherited associated type, retaining
the declaring trait's lexical context. A supertrait's argument or associated type may also be
[an associated type of the trait itself](../tests/conformance/trait_resolution/supertrait_own_member.vva),
as in `trait Child: Parent<Out = Self::Mid>`. Cyclic associated-owner dependencies
produce a located `E_RECURSION` refusal.
Signature comparison imports concrete parent equations only after proving the
selected implementation's complete premises, then refreshes projected impl
predicates. Predicate checking retains the enclosing implementation identity.
This adds no checked-IR type, operation or trusted trait evidence. The existing
current-trait precedence is an valvalia extension: Rust reports E0221 when a
trait and a parent both declare that name. The [35 focused cases](../tests/conformance/self_item)
and [source/IR/refusal and optional Rust matrix](../tools/self-item-test.sh)
keep that extension separate from the shared Rust outcomes.

Fully qualified associated types and immediate calls retain the receiver type,
declaring trait and member independently: `<T as Source>::Item` and
`<T as Source>::value()` cannot select an inherent member or another trait's
same-spelled item. Aliased traits, nested projections, explicit receiver arguments
and method type arguments use the same selection. Projection results can occur
inside other types and in `where` predicates; conditional implementation selection
proves these predicates before exposing a witness. Qualified and unambiguous
shorthand projections denote the same source type. Unused nominal declarations
and trait method signatures retain their obligations.
An associated type in the target of an implementation, also through an alias,
is replaced by the type it names: `impl K for <u8 as Tr>::X` is found and compared
as an implementation for that type. It is refused where the declarations as written
do not settle that type: it depends on a parameter of the implementation, as in
`impl<T: Tr> K for (T, T::X)`, on a bound, or on a named length.
Forwarding `<F as Parser<I>>::Error` as an associated type carries its declared
bounds from the exact `F: Parser<I>` assumption, so `Error: ParseError<I>` uses
that same `I` during generic implementation checking.

A chained call such as `<T as Source>::Item::make()` selects an associated
function on the projected receiver. Its declared trait must be in scope; inherent
functions on a concrete receiver use ordinary precedence. The checked generic
selection survives specialization, including when the concrete type has another
same-spelled inherent function. Nested qualified receivers and method type
arguments keep the same identity. Provided associated function bodies use the
selected trait's parameter scope; an implementation's generic names cannot
capture the provided method's own parameters. Associated equality constraints belong on
bounds; bindings in an `as` clause, such as `<T as Source<Item = i64>>::Item`,
are located refusals.

An `as` clause, impl header or bound names the trait declaration through its
module path or an exact import alias. A member suffix inside the trait path
produces a diagnostic at that path, including in unused declarations.

Associated definitions resolve one requested member at a time. Finite sibling
chains, decreasing generic families and nominal recursion through indirection
are supported. Transparent direct/mutual cycles and expanding associated-type
queries reject with located diagnostics, including in unused implementations.
Only completed concrete queries are cached; definition checking does not reuse
results across changing rigid assumptions.

Implementation signature proofs normalize qualified equality values for the
current receiver. A qualified equality value requiring a separate concrete
implementation may remain a located refusal.

A [declared trait bound on a compound type](../tests/conformance/pass/where_compound.vva)
such as `where Row<T>: Read<T>` is available while checking a generic definition.
The bound applies to that exact receiver and trait application. Each use must
prove it after substitution. A fully concrete target still needs evidence at
the definition. Builtin properties of a compound type follow its structure.

Associated and concrete type predicates apply to functions, nominal types, aliases,
traits and implementations. A method implementation cannot strengthen its declared
predicate. Invalid concrete predicates and missing trait/member evidence reject
at the source form. Trait const arguments, generic associated families,
standalone qualified function values, builtin-trait qualification and recursive
where assumptions requiring a lazy contract remain located refusals. These forms add no checked-IR
operation or trusted trait proof. Queries preserve the written qualified type and
exact receiver/trait/member references; checked renames update the selected trait
family, and checked body changes run through ordinary admission.
[Qualified path cases](../tests/conformance/pass/qualified_associated_paths.vva),
[predicate cases](../tests/conformance/pass/qualified_where_blanket.vva),
[chained calls](../tests/conformance/pass/qualified_chain_where.vva),
[qualified equality bounds](../tests/conformance/pass/qualified_equality_where.vva).

A call can leave out the type that implements the trait. `Default::default()`,
`From::from(value)` and `<_ as Trait>::make()` take it
[from the arguments](../tests/conformance/trait_paths/receiver.vva) or
[from where the result goes](../tests/conformance/trait_paths/context.vva):
an annotation, a parameter, a field or the function's result. `_` also stands for
[part of a type or of the trait's arguments](../tests/conformance/trait_paths/placeholder.vva),
as in `<Vec<_> as From<_>>::from(values)`. If nothing fixes the type, the call
[needs an annotation](../tests/conformance/trait_paths/reject_open.vva). The chosen
type must [implement the trait](../tests/conformance/trait_paths/reject_bound.vva).
A call on a bound whose inferred trait arguments hold borrows is refused.

A path also calls [a method with a receiver](../tests/conformance/trait_paths/methods.vva),
as in `Pack::size(&pack)`. The receiver is then an ordinary first argument, so
[no reference is added](../tests/conformance/trait_paths/reject_method_value.vva).
A destructor [cannot be called](../tests/conformance/trait_paths/reject_destructor.vva).
`Clone::clone(&value)`, `T::clone(&value)`, `PartialEq::eq(&a, &b)` and their forms on
a named type [work the same way](../tests/conformance/trait_paths/builtin_members.vva),
also where the type derives the trait, and so do
[the members of the two orders](../tests/conformance/trait_paths/order_members.vva),
as in `sort_by(Ord::cmp)`, for a type
[that has the order](../tests/conformance/trait_paths/reject_order_float.vva).
An explicit [PartialEq path](../tests/conformance/trait_paths/text_equality.vva)
can compare two types that support equality with each other. For example,
`PartialEq::eq(&word, "ab")` infers `str` as the right-hand type for a `String`.
An explicit `PartialEq::<String>` still requires a reference to a `String`.

The path of a method, an associated function or a tuple constructor
[is a value](../tests/conformance/trait_paths/values.vva) where nothing calls it:
`map(String::len)`, `map(Shape::Line)`, `unwrap_or_else(Vec::new)`. The value is the
closure that calls the path. A path on `str` types its call too,
[as in `map(str::trim)`](../tests/conformance/trait_paths/str_values.vva). It takes
[as many arguments](../tests/conformance/trait_paths/reject_value_count.vva) as the function,
sees [no private one](../tests/conformance/trait_paths/reject_value_private.vva), and its result
[borrows from its argument](../tests/conformance/trait_paths/reject_value_view.vva) as in the call.
When a method on `T` takes [`self: Box<Self>` or `self: Rc<Self>`](../tests/conformance/method_forms/owned_receiver.vva),
the call consumes the pointer and `Self` remains `T`. This comes before borrowing
the pointer. Another trait that consumes the same pointer [can make the call ambiguous](../tests/conformance/method_forms/reject_owned_tie.vva).
A blanket implementation can take [a shared reference by value](../tests/conformance/method_forms/borrow_copy.vva)
before a method that needs a mutable reference.
An explicit [bound on a constructed type](../tests/conformance/method_forms/constructed_bound.vva)
also supplies methods when checking a generic body. In a type such as
[`PhantomData<fn(T) -> T>`](../tests/conformance/method_forms/pointer_argument.vva), both
the input and the result [must agree on `T`](../tests/conformance/method_forms/reject_pointer_argument.vva).

Members that the compiler provides
[have paths too](../tests/conformance/trait_paths/provided_members.vva), with
[the searches of `str`](../tests/conformance/trait_paths/text_searches.vva): `str::replace`, `str::len`,
`char::is_alphabetic`, `Vec::len`. They take
[only their own type](../tests/conformance/trait_paths/reject_provided_owner.vva), and a view
[keeps the loan](../tests/conformance/trait_paths/reject_provided_loan.vva). They come
[before a trait's member](../tests/conformance/trait_paths/provided_first.vva) of the same name.
So do [the methods of `Vec`](../tests/conformance/trait_paths/vector_members.vva), in a call
[within one receiver form](../tests/conformance/method_forms/vector_trait_forms.vva), unless the elements
[fail a bound of the method](../tests/conformance/method_forms/vector_unmet_bounds.vva). On a slice
such a bound [is an error](../tests/conformance/method_forms/reject_slice_unmet_bound.vva), except that of
`join` and `concat`, [whose result it decides](../tests/conformance/method_forms/slice_result_bounds.vva), also where only
the rows [tell the element](../tests/conformance/method_forms/concat_rows_bound.vva) that the bound is on. In a chain of
references, an implementation for `&T` whose bound `T` fails
[leaves the call to the next one](../tests/conformance/method_forms/reference_unmet.vva). A reference meets
[the bounds that the library gives it](../tests/conformance/method_forms/reference_library_bound.vva), such as
`Display` and [the operators of numbers](../tests/conformance/method_forms/reference_operator.vva), which take
[borrowed numbers](../tests/conformance/operator_traits/borrowed_numbers.vva) and
[any shift count, borrowed or not](../tests/conformance/operator_traits/borrowed_shifts.vva). Of several
implementations that match a receiver, [the bounds on its parts](../tests/conformance/method_forms/bounds_choose.vva)
can leave one. An implementation with an argument that nothing tells
[still counts](../tests/conformance/method_forms/reject_open_argument.vva), also
[beside another trait's](../tests/conformance/method_forms/reject_open_other_trait.vva): the call is refused. The library
has [many of the implementations](../tests/conformance/method_forms/library_bounds_met.vva) that Rust gives its types.
An implementation of the program whose bound names a library trait gives way only where
[Rust surely has no such implementation](../tests/conformance/method_forms/library_bound_known.vva), as for a bound that
[names a type of the program](../tests/conformance/method_forms/library_bound_program_type.vva) or is
[on `Borrow`](../tests/conformance/method_forms/library_bound_borrow.vva) or
[an operator of numbers](../tests/conformance/method_forms/number_operator_missing.vva), which the library declares in full.
Where only this library [lacks it](../tests/conformance/method_forms/reject_open_library_bound.vva), the call is an error, for
[a blanket implementation](../tests/conformance/method_forms/reject_open_library_bound_blanket.vva) and
[through a trait of the program](../tests/conformance/method_forms/reject_open_library_bound_nested.vva) alike, unless
[another method comes first](../tests/conformance/method_forms/library_bound_outranked.vva). A trait's method
named as one that Rust gives `Vec` and the library lacks, such as `capacity`,
[is refused](../tests/conformance/trait_paths/reject_missing_vector_member.vva), unless its receiver form
[comes earlier](../tests/conformance/method_forms/vector_trait_forms.vva). The same holds
[for String](../tests/conformance/trait_paths/reject_missing_string_member.vva),
[`str`](../tests/conformance/method_forms/reject_missing_str_member.vva), `[T]` and arrays. One
[table](../src/resolve/library_owners.vva), taken from Rust 1.101's documentation, says which type owns
each method, not the place where the library writes it. The methods that Rust gives `str` and `[T]`, such as `trim`, `repeat`, `first` and `sort`, come after
[every trait's method](../tests/conformance/method_forms/view_methods.vva) on String, Vec or an array
itself, also in [a path such as `String::repeat`](../tests/conformance/trait_paths/view_paths.vva). A trait written for `str` or `[T]` competes with them
[by receiver form](../tests/conformance/method_forms/view_trait_forms.vva).
`to_string` belongs to `ToString` for every type, so on text, characters and String [another trait's method in the same form](../tests/conformance/method_forms/reject_string_to_string.vva)
makes the call ambiguous, and one [in an earlier form](../tests/conformance/method_forms/to_string_forms.vva) is taken.
`<[T]>::len` and `<Name>::new` name a member
[of the type in the brackets](../tests/conformance/trait_paths/type_owner.vva). In
`Option::as_mut(&mut value)` the
[first argument gives the receiver](../tests/conformance/trait_paths/exclusive_members.vva),
not the declared type of the result.
In `Trait::member(&mut *w)` the type is the one that `w` dereferences to, also
[through its own `Deref`](../tests/conformance/deref_methods/trait_path.vva).
`Self::member(..)` [has the signature](../tests/conformance/trait_paths/self_calls.vva) of the
member it names, in an implementation and in a trait's own body, so a closure around it needs no annotation.

Const `usize` parameters are supported on structs, enums, free functions,
inherent functions and implementation blocks whose receiver or trait arguments
contain each const parameter, as in
`impl<T, const N: usize> From<[T; N]> for Vec<T>`. Every standard collection
[converts from an array](../tests/conformance/trait_paths/arrays.vva) this way,
also one of [borrowed keys and values](../tests/conformance/trait_paths/borrowed_pairs.vva).
From a [shared or mutable slice or array reference](../tests/conformance/trait_paths/slice_vec.vva),
`Vec::from` and `.into()` [clone each element](../tests/conformance/trait_paths/clone_slice_vec.vva)
into a new vector. The elements [must implement `Clone`](../tests/conformance/trait_paths/reject_slice_into.vva).
A cloned reference [still borrows its original referent](../tests/conformance/trait_paths/reject_slice_vec_escape.vva).
Nominal applications retain the defining declaration and every const argument,
even when a parameter does not affect storage. A type with const parameters can derive `Copy`, `Clone`, the comparisons
([cases](../tests/conformance/const_nominal/derives.vva)) and `Default`, which asks nothing of the const parameter
([case](../tests/conformance/const_nominal/derived_default.vva)). Constructors infer standalone dimensions from their fields or accept explicit arguments, such as
`Matrix::<2, 3> { rows: [[1i64, 2, 3], [4, 5, 6]] }`.
Const parameters can appear as array lengths, repeat counts, ordinary `usize`
expressions and explicit function/method arguments. Calls infer const values
from array or nominal arguments or use decimal `usize` literals and in-scope
const parameters. A [computed argument](#computed-dimensions) uses braces
around one const call or [expression](#named-constants-and-length-expressions). Mixed type/const parameters, borrowed array
receivers, associated array results, recursive calls and opaque-result
captures retain the same parameter identity.
Static methods on non-generic receivers accept explicit method arguments.

Definition checking keeps each symbolic count distinct from every literal and
from sibling parameters, including unused definitions and conditional branches.
An implementation for `[T; 0]` supplies no evidence for `[T; N]`; comparing `N`
with zero does not establish type equality. A symbolic array repeat requires
`Copy` even when a later call chooses zero or one. Overlap checking treats const
variables independently from type variables. Specialization emits existing
concrete arrays, repeats and integer values; there is no new checked-IR type,
operation or proof rule. The private storage used during discarded definition
checking never establishes an array length equality.

Array type lengths also accept checked products of decimal `usize` literals and
in-scope const parameters, with parentheses: `[T; R * C]`. Product factors retain
exact symbolic identity. Reordering or regrouping factors and folding literal
coefficients preserve dimension equality, so `R * C` equals `C * R` and
`2 * (N * 3)` equals `6 * N`. A numeric product does not determine its factors;
supply those const arguments explicitly or infer them from other arguments.
Inferring one whole length from a product remains supported.

Every concrete specialization checks dimension multiplication before creating
its ordinary array type. An unrepresentable product refuses with
`E_CONST_OVERFLOW`; it never wraps. Normalization requires the product of all
nonzero factors to fit `usize`, even beside a zero factor, so zero cannot hide
an overflowing intermediate product. Zero lengths themselves remain legal.
A zero dimension supplied where a nonzero shape is required refuses with
`E_TYPE`, as do different nominal dimensions, including shapes with equal
storage size. These rules do not introduce a checked-IR type or checker rule.

Const parameter types must resolve to the builtin `usize`. Other const types,
const defaults and const parameters on aliases/trait
declarations or trait methods remain located source boundaries. General symbolic
products in impl receiver or trait selection patterns also refuse: overlap and
selection do not solve factor equations. Concrete products and products that
normalize to one parameter are supported in those patterns. Selection validates
the normalized receiver and trait arguments after expanding aliases and omitted
type defaults; a supplied argument replaces its unused default.
Where predicates whose written target contains a symbolic array length also
remain a located boundary.
Queries retain written const parameters and symbolic array lengths, report const
parameters as `usize`, and identify references in both type and value positions.
Checked const-parameter renames update those references when the replacement
spelling is fresh in the complete enclosing item and all use sites are exact.
Ambiguous or capturing renames retain a located refusal. Checked body edits
revalidate symbolic identities before committing source changes.

A name in an array type length can refer to a visible module constant
declared with the builtin `usize` type.
The name may use a module path or a lexical import. For a bare name, a const
parameter of the same name takes precedence. Resolution uses the constant's value
as an ordinary concrete length and retains the written reference for queries
and checked rename.
[Const array cases](../tests/conformance/pass/const_generic_arrays.vva),
[const receiver cases](../tests/conformance/pass/const_generic_borrowed.vva),
[distinct opaque captures](../tests/conformance/fail/const_generic_opaque_identity.vva).

Argument-position `impl Trait` introduces a distinct anonymous generic parameter

for each occurrence, including through references, tuples and ordinary type
arguments. Multiple bounds, callable bounds and inherent/trait method parameters
use the same definition-site and concrete bound checks as named parameters.
Explicit call type arguments select only written named parameters; anonymous
parameters are inferred independently and cannot be chosen through a turbofish.
Trait implementations preserve whether a method parameter was anonymous.
Source queries retain the written `impl Trait` bounds and checked changes reparse
that ordinary form. Anonymous parameters are not separate editable declarations.
Nested `impl Trait` inside another bound, function-pointer signatures, local/type
aliases remain located unsupported forms.
[Argument cases](../tests/conformance/pass/argument_impl_trait.vva).

Direct return-position `impl Trait` on free and inherent functions exposes the
written bounds while retaining one hidden concrete result type per definition
and captured type arguments. Different producers and different captured type
arguments retain distinct source identities even when their concrete layouts
match. Every producer is checked under rigid parameters, including unused
definitions; every caller is checked against the opaque contract, including
nongeneric callers. Hidden fields, inherent methods and unadvertised `Copy` are
unavailable. Automatic `Send` and `Sync` facts follow the checked hidden layout.
Concrete execution uses ordinary layouts and functions through the unchanged IR
checker. Returned `Fn`, `FnMut` and `FnOnce` closures preserve source-checked
capture and method choices across specialization.

An immediate or later use of an advertised opaque callable can determine the
producer's type and const arguments: `identity()(42i64)` and
`let callable = identity(); callable(42i64)` use the same declared signature.
Result annotations, rigid generic callers, nested generic calls and imported
aliases retain these equations. Each solved application belongs to its exact
source call and resolved producer. Hidden fields, implementation bodies and
concrete layout equality supply no inference evidence. Unconstrained parameters,
conflicting uses and missing declared bounds still refuse.

Written reference parameters, including transparent reference aliases, may use
solved referent types for their ordinary reborrow and array-to-slice coercions.
An inferred bare type parameter remains a move, including through an identity
alias. After operand evaluation, saved inference completes only unresolved
arguments. Explicit arguments, source-context coercions and operand-derived
bindings retain precedence; ordinary argument/result checks and declared bounds
still apply. Named and anonymous argument parameters follow the same rule.
[Opaque callable inference cases](../tests/conformance/opaque_inference/).

When the opaque result has no written lifetime bound and its hidden value is
view-free, an advertised callable may return views supplied by its arguments.
A result leaf from a type parameter selects only the corresponding leaves of
arguments written using that same parameter. Equal concrete types leave
distinct parameters independent. An elided result requires a single elided
argument region. Named output regions require separate caller-region support.
The returned loan follows the selected argument independently of later calls
or destruction of the callable. Concrete closure origins must fit the
advertised contract. Captured views and trait-method positional loans remain
separate source rules.
[Shared](../tests/conformance/pass/opaque_callable_shared.vva) and
[exclusive](../tests/conformance/pass/opaque_callable_mutable.vva) cases exercise
both execution engines.

Associated-type equalities in argument and result bounds use the ordinary
declared constraint rules. In an inherent result such as `impl Source<Item =
Self>`, the equality captures the producer's `Self`; a later method call binds
its own receiver separately. Qualified associated paths may use advertised
equalities and associated bounds. Unwritten associated types and additional
traits of the hidden result remain abstract.

View-bearing opaque results require one explicit result lifetime bound such as
`+ 'a` or `+ 'static`; reference leaves preserve that contract through calls and
unused-body checking. Lifetimes inside a callable argument signature do not
become lifetime bounds on the returned value. Source queries retain `impl Trait`
for declarations and local bindings. Checked body replacement may change the
hidden layout; such programs use full source-bound frontend construction after
an edit, while unchanged authenticated images remain reusable.
Nested result positions, trait method results, recursive hidden-result inference,
multiple independent result lifetime bounds, and implicit lifetime capture of
view-bearing generic results remain located unsupported forms.
[Result cases](../tests/conformance/pass/return_impl_trait.vva),
[returned closures](../tests/conformance/pass/return_impl_trait_callable.vva),
[opaque queries and edits](../tools/return-impl-trait-test.sh).

Unused generic function/impl/default bodies and unreachable expressions check under
rigid parameters through production elaboration and ownership checking, without
sampling concrete types. Bounds, associated relationships, method signatures and
explicit arguments check. Selected trait/source methods and receiver dereference
counts survive specialization; newly applicable inherent methods cannot replace
them. Rigid verification types/functions never reach execution.
[Generic selection](../tests/reference/generic_selection.vva).

| Trait operation | Meaning and lowering | Rejection or rewrite |
| --- | --- | --- |
| Clone / PartialEq methods | Typed receiver/argument/result contracts; Copy provides Clone evidence and Eq provides PartialEq. Explicit builtin nominal implementations validate required methods, modes and arity. | Ambiguous builtin/source methods reject. Same-spelled user traits are distinct. |
| == / != | Evaluate operands once left-to-right. Read scalar left before RHS effects; borrow nominal owners. [References compare their referents](../tests/conformance/operator_traits/mixed_references.vva) even if one is mutable and the other shared. This applies at each paired layer. The referents still need [equality](../tests/conformance/operator_traits/reject_mixed_bound.vva). Beside a String, an operand of still unknown type may be text; it is read as String only when nothing else types it. Explicit ne executes, otherwise negate eq. | Inherent methods/user PartialEq spellings do not replace the selected builtin contract. |
| Copy/Clone/PartialEq/Eq/PartialOrd/Ord derives | Validate structural fields, supertraits, conditional generic assumptions and coherence even when unused. Generated monomorphic functions use ordinary IR checking and memoized identities. | Duplicate/overlapping implementations and invalid fields reject. Other unsupported derives report E_UNSUPPORTED. |
| Clone derive | Visit fields in order, selecting builtin traits rather than inherent methods. Nongeneric Copy nominal derives copy wholesale, including lifetime-only declarations; type-generic derives call field Clone even if a specialization is Copy. Explicit Clone still wins. | Default view-bearing clone_from needs a mutation contract. |
| Equality derive | Compare tags and short-circuit active fields in declaration order, including tuples/arrays/nested Vec/boxed recursion. Eq has no method. | Fields need the proper selected evidence. |
| Ordering derive | Compare [enum discriminants](../tests/conformance/scalar_order/enum_discriminants.vva) by numeric value, then fields in declaration order. Arrays, slices and Vec compare lexicographically. A decisive unordered float stops comparison and makes all four relations false. str/String compare UTF-8 bytes. | Ordering does not use custom PartialEq as an equality oracle. |
| Default derive | Ordinary generated implementation using field defaults under declared bounds. | Unsupported field evidence rejects. |
| Hash derive | Ordinary generated struct/enum implementation with qualified field calls in declaration order and conditional generic Hash bounds; enum tags precede fields when multiple variants exist. | Every field must implement the canonical Hash trait even when the generated method is unused. Existing heap-view field boundaries remain; const-nominal structs and enums are supported. |
| Explicit Copy | `impl Copy for T { }` beside a [written or derived Clone](../tests/conformance/trait_resolution/written_copy.vva), in the package of the type. Each field must be Copy under the written bounds. A value that does not meet them moves. | The target takes every parameter as its own; `impl Copy for Pair<i64>` is E_UNSUPPORTED, and so are bounds other than Copy, Clone, Sized and those of the declaration. |
| Explicit PartialOrd/Ord | A [written order](../tests/conformance/written_order) for a nominal type, also a generic one. The operators, `sort`, `BinaryHeap` and the extrema of iterators use PartialOrd; `cmp` and the lookup in ordered maps use Ord. A container compares its elements by the same trait, each pair once. A type without type parameters that derives both derives PartialOrd from Ord. | `partial_cmp` and `cmp` are required, the other methods may be written. The parents must be implemented. An order between two types is not supported. Building a BTreeMap or BTreeSet from many keys whose two orders disagree follows Ord; Rust leaves it open. |
| Explicit Data/Send/Sync | Not implemented as source impls. | Use structural predicates, or ordinary methods. |

The default `clone_from` clones the source, replaces the destination and drops the old value.
For two `Some`, two `Ok`, two `Err` or two `RefCell` values, it
[updates the existing payload](../tests/conformance/library_payloads/clone_from.vva)
with the payload's own `clone_from`. A [change of variant](../tests/conformance/library_payloads/variant_change.vva)
still clones and replaces. A [nested vector](../tests/conformance/library_payloads/nested_clone_from.vva)
drops any excess tail first, updates the common prefix in order, then clones new elements.

By default `ne` negates `eq`. `Rc` and `Box` forward both predicates to the payload.
`Rc`, `Box`, `Cell` and `RefCell` also [forward each of the four relations](../tests/conformance/library_payloads/predicates.vva),
including a written `lt`, `le`, `gt` or `ge` that uses a different algorithm from `partial_cmp`.

`clone` on a reference follows Rust. On `&&T` it copies the inner reference
([case](../tests/conformance/nested_references/clone_inner.vva)); `(**value).clone()` clones the T. On `&T` it
clones the T, or copies the reference when T [has no Clone](../tests/conformance/nested_references/clone_without_clone.vva).
Another visible trait with a method `clone` is weighed by receiver form: the earlier form
[wins](../tests/conformance/nested_references/clone_other_trait.vva), and two in one form are
[E_TRAIT](../tests/conformance/nested_references/reject_clone_other_value.vva). So `clone(self)` on the referent
[comes before](../tests/conformance/nested_references/clone_form_order.vva) Clone and the type's own `clone(&self)`.
Lookup uses the types known at the call. A [later push](../tests/conformance/nested_references/reject_clone_open_vec.vva)
or [numeric default](../tests/conformance/nested_references/reject_clone_open_integer.vva) cannot resolve a tie.
For a closure, lookup considers Clone even before checking whether the
[captures allow it](../tests/conformance/nested_references/reject_clone_mut_capture.vva).
A [qualified call](../tests/conformance/nested_references/clone_mut_capture.vva) selects the other trait directly.
A method of a blanket implementation such as `impl<T: Clone> Own for T` applies to `&T` before `T` in the same way
([case](../tests/conformance/nested_references/blanket_inner.vva)), so `to_owned` on `&&str`
[gives the `&str`](../tests/conformance/nested_references/owned_inner.vva), not a String.
A method that takes `self` by value [takes the reference itself](../tests/conformance/nested_references/blanket_value.vva),
not [a copy of its target](../tests/conformance/nested_references/reject_blanket_value_bound.vva).
For text or a slice as a place, such as `words[1..]`, it [takes the borrow of the place](../tests/conformance/method_forms/blanket_place.vva).
A blanket method with `&self` [does not reach the slice](../tests/conformance/method_forms/reject_blanket_place_by_reference.vva) unless its parameter is `?Sized`.
Direct calls to `clone_from` on Box, arrays and Vec remain unsupported.
The library can update these containers inside an existing payload.
The same update selects a [written `clone_from` on elements holding references](../tests/conformance/library_slice5/clone_one_arm.vva).
Without an update method, the library copies the origins of the cloned value
through ordinary assignment ([case](../tests/conformance/library_slice5/view_items.vva)).
General source trait-default execution is unfinished.

Executables remain monomorphic. Generic definition evidence is not a complete independently replayable generic/witness IR contract and does not fully model arbitrary hidden reference content or external mutation effects.
Concrete specializations still receive complete IR provenance checking.

### Borrowed trait objects

`&dyn Trait` and `&mut dyn Trait` borrow a concrete implementation through
a sealed interface. A let annotation, function argument or return type can
coerce `&T` or `&mut T` into that interface after ordinary implementation
selection. Exclusive borrows can be shortened to shared borrows. Calling a
method reborrows the object with the method's receiver mode, so a shared method
can precede later mutation through the same exclusive object.

When a local or return type names a trait object, [each branch of an `if`](../tests/conformance/dyn_trait/if_objects.vva)
can supply a different concrete implementation. This also works for a boxed
trait object. [Both branches must implement the trait](../tests/conformance/dyn_trait/reject_if_object.vva),
even if a caller selects only one.

`trait Value { fn value(&self) -> i64; }` defines an interface whose
`fn read(value: &dyn Value) -> i64 { value.value() }` can receive different
concrete implementations at runtime. Default methods use the same checked
implementation selection. Each slot fixes all argument/result types and the
origins of returned references; receiver-elided results keep the receiver's
loan, including through aggregates. Objects may occupy local view aggregates,
parameters and results, but cannot outlive their concrete payload or enter
owned heap containers. Shared objects are Copy; exclusive objects are affine.

The interface admits one nongeneric trait with `&self` or `&mut self`
methods, no associated types or generic methods. Its supertraits meet the same
conditions; `Send` and `Sync` only ask something of the payload, and make the
object `Send` or `Sync`. The object has
the methods of every trait in that closure, each trait once. A name that two of
them declare is ambiguous in a dot call, and `Named::name(object)` selects one.
The object type implements each of these traits, so it can be the argument of
`T: Named + ?Sized` or of a format string. In a dot call its methods, like those
that a type parameter's bounds name, count as the type's own: another trait's
method of that name is taken only in an [earlier receiver form](../tests/conformance/dyn_trait/receiver_order.vva).
A method of a trait that is private there is `E_PRIVACY`. `impl Extended for dyn Shape`
is [`E_UNSUPPORTED`](../tests/conformance/dyn_trait/reject_object_implementation.vva): in Rust it holds for `dyn Shape + 'static` only, and
implementation selection here erases object lifetimes. Implement the trait [for every `T: Shape + ?Sized`](../tests/conformance/dyn_trait/object_extension.vva)
or for `Box<dyn Shape>` instead. An implementation of a trait that the object already has is `E0371`. A
[blanket one with `?Sized`](../tests/conformance/dyn_trait/supertrait_blanket.vva) may cover the object; where its bounds do not hold for the
object type, the object keeps the methods but does not meet a bound on that trait. An object does not coerce to an object of its supertrait.
A method's
`#[authority(...)]` declaration supplies its erased slot ceiling; an absent
method declaration supplies the existing empty erased ceiling. Explicit
capability arguments and capability-bearing payloads retain ordinary loans,
ownership and returned-view checks. A borrowed view acquires no payload cleanup
obligation.
Rust-incompatible trait signatures report `E0038` at the `dyn` token.
Generic supertraits, associated-type bindings, lifetime-generic methods, by-value
receivers and `Self: Sized` method exclusions retain their specific refusals.

### Owned trait objects

`Box<dyn Trait>` owns a concrete payload and its allocation for the same
interface shapes. An expected type in a binding, argument, result, field or
`Vec` element position can coerce `Box<T>` to `Box<dyn Trait>`. For example,
`let components: Vec<Box<dyn Component>> = vec![Box::new(First), Box::new(Second)];`
uses ordinary implementation selection for both concrete types. The expected
pointee can come from an [enclosing type or earlier argument](../tests/conformance/pass/box_expected_pointee.vva).
When the [box comes first](../tests/conformance/fail/reject_box_first_pointee.vva),
its concrete pointee fixes an otherwise open type parameter.
An [inline constructor](../tests/conformance/pass/box_constructor_site.vva) can
use the expected field type. A [later use of a local](../tests/conformance/fail/reject_box_late_pointee.vva)
cannot change the type of a box inside it. This also holds for
[a box inside another box](../tests/conformance/fail/reject_box_nested_local.vva).
The coercion transfers the existing allocation. Receiver lookup considers methods on the box
before dereferencing it to the interface. A shared method can borrow the box's
payload, and an exclusive method needs mutable access to the box. `&*owner` and
`&mut *owner` create borrowed trait objects using the owner's loan.

The erased box moves like any other box. Its destruction runs the concrete
payload's custom destructor and field cleanup before releasing the allocation.
Explicit drop, scope exit, replacement and early return use the same cleanup.
The payload cannot contain views. Its capabilities remain affine owners.
A trait-level `#[drop_authority(file_close, file_write)]` bounds complete
owning cleanup, including custom Drop and every structural field cleanup.
An absent attribute means empty owning cleanup; it does not constrain static
destruction of the concrete type. Methods and destruction have independent
promises. Every owning witness is checked even when unused, and borrowing an
owner does not charge its cleanup promise. `Rc<dyn Trait>` and
`Rc<Box<dyn Trait>>` share an erased value whose cleanup needs no authority.
Downcasting remains outside the supported forms.

### Closures as values

`dyn Fn(A) -> R`, `dyn FnMut(A) -> R` and `dyn FnOnce(A) -> R` erase a closure or
a named function. `Box<dyn Fn(A) -> R>` owns it, so it can sit in a struct field
or a `Vec`, and `&dyn Fn(A) -> R` or `&mut dyn FnMut(A) -> R` borrows it:

```rust
struct Rule { name: String, test: Box<dyn Fn(&Line) -> bool> }
rules.push(Rule { name, test: Box::new(move |line| line.size > limit) });
if (rule.test)(line) { }
```

The expected type gives the closure its parameter types. A closure can fill a
less demanding type, for example an `Fn` closure in `dyn FnMut`. An erased
closure also satisfies a callable bound, so it can be passed to `map`.
Calling a `Box<dyn FnOnce>` consumes the box. `struct Rule<F: Fn(A) -> R>` keeps
the closure's own type and needs no box.

The type is a [trait interface](#owned-trait-objects) with one method, and the
closure's captures are its payload. The checked IR has no separate form for it.
Captured values drop once, in Rust's order. No field can move out of a type with
its own `Drop`, so a `move` closure that reads such a field takes the whole value;
a `Copy` field is copied
([case](../tests/conformance/closure_values/move_dropped_owner.vva)). A closure that consumes its captures
is moved into a second allocation when it becomes `Box<dyn FnOnce>`.

A closure can [replace a captured value](../tests/conformance/closure_values/assign_capture_drops.vva)
on each call. The incoming value is evaluated before the previous one drops.
A [stored reference](../tests/conformance/closure_values/assign_capture_view.vva) still
[requires its owner to live](../tests/conformance/closure_values/reject_assign_capture_view.vva)
through its last use. A consuming closure can [reinitialize a field](../tests/conformance/closure_values/reinitialize_capture.vva)
that it moved out on one branch.

A boxed closure cannot hold a borrow, even where Rust would accept it with a
lifetime: use `move` and owned captures. Calls and drops of erased closures
promise no host operations, results contain no views, and an erased closure
cannot be called in a `par` arm. A `Box::new(|x| ...)` of an `Fn` closure can be
called directly. As in Rust, one that changes or consumes its captures needs the
written type `Box<dyn FnMut(..)>` or `Box<dyn FnOnce(..)>`. [Cases](../tests/conformance/closure_values/)

## Declared regions and closures

Fixed callable input regions create private definition-verification obligations.
Reference leaves through aliases/tuples/nominal fields must outlive required regions
using input facts and declared/implied outlives edges; local storage cannot prove a
universal input region. Helper calls transport fixed type-family leaf requirements.

A result's declared lifetimes hold at every depth, not only for its outer view.
`fn f<'a, 'b>(n: &'a Word<'a>) -> &'a Word<'b> { n }` is refused, as in Rust, whether or
not the function has type parameters. The compiler follows each view
[from the result back to the parameters](../tests/conformance/result_regions/kept.vva):
through locals, fields, [elements](../tests/conformance/result_regions/reject_element.vva), pushes
and [calls](../tests/conformance/result_regions/reject_through_call.vva), and into
[a type that views itself](../tests/conformance/result_regions/reject_recursive.vva). Behind an
exclusive view the lifetimes [must be equal](../tests/conformance/result_regions/reject_exclusive.vva).
Where a view moves in a way this does not follow, such as through a closure, a function
with type parameters needs one exact storage for each descriptor. A function without them
is then accepted, and each call checks what its result borrows.

A returned closure that stores a view answers for the lifetimes of its function in the same
way, [also where nobody calls it](../tests/conformance/result_regions/reject_uncalled_store.vva).
A callee's own borrow of a generic value [is no lifetime of the value](../tests/conformance/result_regions/uncalled_taken.vva)
that it returns.

A parameter and an annotated local keep the lifetimes of their types for the whole body.
`fn f<'a, 'b>(mut v: Vec<&'a str>, s: &'b str) { v.push(s); }` is refused, as in Rust, and so is
[an assignment](../tests/conformance/declared_lifetimes/reject_assign.vva) between two omitted
lifetimes. A longer lifetime can go in, and a new local without a written type takes the
[shorter of the two](../tests/conformance/declared_lifetimes/kept_storage.vva). A view that enters
in a way the compiler does not follow is accepted, and each call checks what it borrows. An
exclusive reference put in the place of another is asked only for lifetimes that are long
enough, where Rust asks for equal ones behind it.

A lifetime has to be [declared](../tests/conformance/declared_lifetimes/names.vva) by the item that
writes it or by the implementation or trait around it
([refusal](../tests/conformance/declared_lifetimes/reject_function.vva)).

If an associated type uses a lifetime of its implementation, the self type,
the trait arguments or an equality bound must [determine that lifetime](../tests/conformance/trait_regions/determined_members.vva).
For example, `I: Iterator<Item = &'a T>` determines `'a` once `I` is known.
[Repeating the implementation's own output](../tests/conformance/trait_regions/reject_open_self_equality.vva)
cannot determine it. An undetermined lifetime here is [refused](../tests/conformance/trait_regions/reject_open_member.vva)
(Rust's E0207).

When an implementation defines its item as a shared reference, a method
returning `Self::Item` can [lend a record from a slice](../tests/conformance/member_regions/associated_item_text.vva).
The text in that record may outlive the slice. Its [owner must still live](../tests/conformance/member_regions/reject_associated_item_text.vva)
for as long as the caller uses the text.

A trait implementation is checked even if no call uses it. Repeating a bound
on one parameter with [different lifetime arguments](../tests/conformance/trait_regions/reject_ambiguous_premise.vva)
can leave the bound ambiguous. A bound on the implementation itself cannot
[require a different associated type](../tests/conformance/trait_regions/reject_own_definition.vva).
A requirement that repeats the same application on an
[ever larger receiver](../tests/conformance/trait_regions/reject_growing_receiver.vva) is refused.
[Different type arguments or associated types](../tests/conformance/trait_regions/distinct_premises.vva)
can prevent the repetition. A bound checked only [after the recursive requirement](../tests/conformance/trait_regions/reject_growing_first.vva)
comes too late to stop the search.

An omitted lifetime in an implementation's header, as in `impl Part<'_>`, is
[one lifetime for all its methods](../tests/conformance/trait_regions/header_lifetimes.vva), and
[not that of another input](../tests/conformance/trait_regions/reject_header_record.vva).

A method can return `&Word<'a>` from `&self`. The omitted lifetime is
[the receiver's](../tests/conformance/receiver_results/values.vva), the named one keeps its own source, and
[neither supplies the other](../tests/conformance/receiver_results/reject_named.vva).
A view behind a call's result has the lifetime that the called signature names there, and
[comes from the inputs of that name](../tests/conformance/named_results/values.vva), not from
[another view of the same type](../tests/conformance/named_results/reject_first.vva). Behind an exclusive view a lifetime
[cannot be shortened](../tests/conformance/named_results/reject_shortened.vva).
A method may [search with a closure](../tests/conformance/named_results/search.vva)
and return the matching record by reference. After checking what the closure
captures, the compiler still follows the returned views back to their declared
regions, including the [fields behind the borrow](../tests/conformance/named_results/reject_search.vva).
A shared view copied out of such a result, as in `let text = self.peek().text;`, [no longer borrows the
receiver](../tests/conformance/copied_views/values.vva). It keeps the loans of the views of its type stored there. Where the
result can lie [behind a stored reference](../tests/conformance/copied_views/reject_behind.vva), or in a cell, the receiver stays borrowed.

A generic result borrows from every argument whose region it shares, whatever the body returns. In
`fn first<I: IntoIterator>(v: I, w: I) -> I::IntoIter { v.into_iter() }` the iterator
[keeps `w` borrowed too](../tests/conformance/signature_sources/reject_iterator.vva), so an edit inside the body cannot break a
caller. An argument [with a region of its own](../tests/conformance/signature_sources/values.vva) can end first. For a member such as
`G::Out` the implementation [decides which regions are shared](../tests/conformance/signature_sources/reject_member.vva).
A bound with a lifetime counts too: `A: Pick<'a, Out = &'b str>` makes `A::Out`
[borrow from the inputs of both](../tests/conformance/signature_sources/reject_bound_lifetime.vva), and `I: IntoIterator<Item = T>` ties
[a result of type `T` to `I`](../tests/conformance/signature_sources/reject_bound_member.vva), from which
[it can come as well](../tests/conformance/signature_sources/bound_lifetimes.vva).
A record that the call [moves whole](../tests/conformance/member_regions/whole.vva) keeps each of its views in its place, so
one view of it does not hold the owner of another, also where Rust
[refuses that](../tests/conformance/member_regions/field_order.vva). A record that the implementation
[builds itself](../tests/conformance/member_regions/reject_whole_rebuilt.vva) has no such places, and an order that its fields
declare [counts](../tests/conformance/member_regions/reject_built_order.vva).

When a bound fixes a member to a shared reference, as in `I: Iterator<Item = &'a T>`, the
[returned item](../tests/conformance/signature_sources/member_borrows.vva) can keep the storage supplied by `I`
for `'a` after the call's borrow of `I` ends. This includes a borrowed iterator that
forwards the item type. A predicate can borrow a local for the call. A
[callback returning the item](../tests/conformance/signature_sources/reject_member_capture.vva)
must supply the item's lifetime.
A [local or closure parameter](../tests/conformance/signature_sources/member_locals.vva)
can name that lifetime on the item. This [does not extend another borrow](../tests/conformance/signature_sources/reject_member_local.vva).
A [different lifetime](../tests/conformance/signature_sources/reject_member_lifetime.vva)
still needs its own source.
A function outside a sealed type can [forward its views](../tests/conformance/signature_sources/sealed_forwarded.vva), since
naming a borrow behind a private field [reads nothing](../tests/conformance/signature_sources/reject_sealed_read.vva). The views
[keep borrowing the source](../tests/conformance/signature_sources/reject_sealed_outlives.vva).
Sealed and unsealed views lend under the same lifetime rules. If a method's
signature lets it store a borrow from a view in a sibling field, that field
[cannot outlive the source](../tests/conformance/invariants/reject_sealed_sibling_lifetime.vva)
even when the method only reads the view. [Keeping both sources live](../tests/conformance/invariants/sealed_sibling.vva)
allows the call and later use of the field.
When a direct call returns an exclusive reference, or a value whose references include an exclusive one
and all name one lifetime, it [keeps a shared argument](../tests/conformance/signature_sources/reject_shared_argument.vva)
of that lifetime borrowed through the result's [last use](../tests/conformance/signature_sources/shared_argument.vva).
The shared argument cannot supply the writable reference. A copy of the shared borrow stays live beside the result.
This rule covers shared reference parameters. It does not cover a shared argument nested in a record,
a result with several regions or a call through a function value.
A [cursor](../tests/conformance/taken/mixed_cursor.vva) can return a shared key
and an exclusive value from one entry and advance while the pair is live. Both
references must come from the same [exclusive slot](ir.md#taken-views). Each
result stays separate from the other and from what remains in the slot. A
[copy of the key reference](../tests/conformance/taken/reject_mixed_cursor.vva)
keeps the owner borrowed.
A member taken from behind `&mut I`, as in `fn one<I: Iterator>(a: &mut I, b: &mut I) -> Option<I::Item>`, still borrows from
what the body returns. An exclusive reference borrowed for its own lifetime, as in `fn f<'x>(b: &'x mut &'x mut i64)`, can be used
again after the call.
Rust refuses more callers there.

A [list cursor](../tests/conformance/own_stores/list_cursor.vva) can follow links and store
the node it reaches through an exclusive reference. The starting reference must
[outlive the stored view](../tests/conformance/own_stores/reject_list_cursor.vva).
The caller [keeps the list borrowed](../tests/conformance/own_stores/reject_list_cursor_write.vva)
while it uses that view.

A recursive type can give the next node its lifetimes [in the other order](../tests/conformance/exchanged_regions/values.vva).
The checker does not tell its nodes apart. A function that keeps the two lifetimes separate can read
such a value, but it cannot [store](../tests/conformance/exchanged_regions/reject_store.vva),
[return](../tests/conformance/exchanged_regions/reject_read.vva) or
[move](../tests/conformance/exchanged_regions/reject_closure.vva) a view under either of them, even where Rust accepts it.
A generic function can return the [whole value](../tests/conformance/result_regions/exchanged.vva), but
[not one of its nodes](../tests/conformance/result_regions/reject_exchanged.vva).

A local of a closure has one lifetime for every view that it ever holds. A result that comes from
it [keeps all of them borrowed](../tests/conformance/closure_values/reject_local_history.vva), as in Rust.

A fixed closure input cannot satisfy a fresh higher-ranked input.
On a function type parameter, `F: for<'a> Fn(&'a T) -> U` accepts one named
binder used once on a direct input reference. `FnMut` and `FnOnce` follow the
same rule for owned results. `Fn` and `FnMut` also support lending bounds such as
`F: for<'a> Fn(&'a T) -> &'a U` and
`F: for<'a> FnMut(&'a mut T) -> &'a mut U`. The result follows the bound's
one direct reference input, freshly borrowed on each call. With one direct
reference input, `F: Fn(&T) -> &U` and `f: impl Fn(&T) -> &U` elide the binder.
Monomorphized closures use the existing return-origin contracts for identities
and descendants such as slice elements.

An ordinary free function can be used as a callable value in
`values.iter().map(twice)`, `let f = twice; f(&value)`, or a generic
`Fn`, `FnMut` or `FnOnce` argument. A generic item needs a concrete
application, such as `identity::<i64>`. Context can infer omitted arguments.
The value has an empty Copy environment. Its type identifies the resolved
declaration and its concrete type and const arguments. Imports and transparent
type aliases preserve that identity. Separate declarations or applications
have distinct types even when their callable signatures coincide.
Specialization uses an ordinary checked call with the selected instance's
authority and return-origin contracts. Elided reference inputs support
lending results. An input record or enum may have a field declared
`&'static T`. The field holds that promise for every caller, so a function
that takes `&Record` can be passed to `map`. A function that demands
`&'static Record` still requires a static borrow of the record itself
([case](../tests/conformance/static_fields/named_item.vva)).
The field keeps the same guarantee when a callback reaches it through
[a capture or a borrowed record](../tests/conformance/static_fields/callbacks.vva).
A [generic predicate](../tests/conformance/static_fields/generic_predicate.vva)
with the bound `Fn(&Record) -> bool` can inspect such a field inside a closure.
The field [still needs static data](../tests/conformance/static_fields/reject_predicate_input.vva).
A predicate that [requires a static borrow of the record](../tests/conformance/static_fields/reject_predicate_receiver.vva)
cannot satisfy this bound.
A callback that [writes a shorter view](../tests/conformance/static_fields/reject_callback.vva)
into the field fails the same check as any other writer.

A free function item can also name the lifetime of its only input. For
example, given `fn lend<'x, T>(v: &'x T) -> &'x T { v }`, the value
`lend::<i64>` satisfies `for<'a> Fn(&'a i64) -> &'a i64`. Each call chooses
its own lifetime. The same rule lets `FnMut` lend two different mutable
inputs while both results are live. A second exclusive loan of the same
input still conflicts with the first.

The function must declare one lifetime and take one direct reference with
that lifetime. An item path can supply type and const arguments, but cannot
select this lifetime explicitly. Its definition must work for every choice
of the lifetime. A helper that requires a borrow for the full named
lifetime can receive the input, but cannot receive a short-lived local.
This form admits no generic bounds or where predicates. After substitution the
referent must be concrete and contain no views. The result must be concrete, and
each view in it must have the same or an elided lifetime. So it can be a
reference, an `Option` or a struct of them, or an `impl Trait + 'x`
([case](../tests/conformance/pass/function_items/named_views.vva)).
An unresolved caller type cannot establish this condition.

The checked body determines the origin of a returned view. Returning
the input itself preserves its identity. Returning an array element
borrows from the array. A closure or adapter that copies a stored view out,
as `table.iter().map(|p| *p)` does, returns the stored view's own loan, so the
result can outlive the table
([case](../tests/conformance/nested_references/passed_on.vva)). A function that
names the lifetimes can return such a view for the view's own lifetime, or for
the shorter one of the table, because a view outlives every view it is stored behind
([case](../tests/conformance/nested_references/passed_on_named.vva)). A static result cannot satisfy a lending bound
even when the input and result have the same written lifetime.
Static inputs, named inputs through aliases, nested views and tied inputs
remain outside this form. A lifetime that occurs only on the result still
requires static backing.
[Shared loans](../tests/conformance/pass/function_items/named_lending.vva),
[exclusive loans](../tests/conformance/pass/function_items/named_exclusive.vva)
and [fixed helper refusal](../tests/conformance/fail/function_items/named_fixed_helper.vva)
exercise these rules.

A callable signature mismatch points to the argument that supplies the item.
When an unnamed lending result holds a loan, the diagnostic names the resolved
function item whose call produced the result.

Keep a lent result within the actual argument's lifetime, and end an exclusive
result's loan before lending that referent again. Returning closure captures or
local storage and declaring static lending
results are refused. The binder cannot be shared by multiple inputs or placed
inside tuple or struct results. Multiple binders, binder outlives predicates,
erased callable view results and lending `FnOnce` are outside this form.

A declared trait application can carry a lifetime on one positional argument.
In a function bound, `T: Trait<&'static X>` requires the static application,
and `T: Trait<&'input X>` uses that function's declared lifetime. A single
binder in `T: for<'a> Trait<&'a X>` requires the application for any input
region. Inline bounds and where clauses share this rule, including
`where for<'a> T: Trait<&'a X>`.

A function can also bind the shared target and one argument together.
In [`where for<'a> &'a T: Mul<&'a T, Output = T>`](../tests/conformance/trait_regions/paired_square.vva),
both references use the same fresh lifetime. An
[implementation with independent lifetimes](../tests/conformance/trait_regions/paired_nominal.vva)
meets that requirement. A [static argument](../tests/conformance/trait_regions/paired_static.vva)
or a [fixed receiver](../tests/conformance/trait_regions/paired_fixed_receiver.vva)
cannot prove it. This form needs a shared reference to a type parameter,
a direct reference argument and associated equalities without views.

A direct call to a generic function can
[pass on a fixed bound](../tests/conformance/trait_regions/forward_input.vva).
For example, given `T: Read<&'a str>`, a helper can require
[`T: Read<&'x str>`](../tests/conformance/trait_regions/forward_where.vva).
The caller's bound fixes `'x` to `'a`. Every input for `'x` must live that
long, including a [second input](../tests/conformance/trait_regions/reject_forward_second.vva).
Neither an [unrelated lifetime](../tests/conformance/trait_regions/reject_forward_unrelated.vva)
nor a [short local borrow](../tests/conformance/trait_regions/reject_forward_local.vva)
suffices. This rule requires a unique matching bound and an independent
input lifetime. A [result view](../tests/conformance/trait_regions/forward_view.vva)
with that lifetime is limited to the caller's fixed region. Even a
[string literal](../tests/conformance/trait_regions/reject_forward_view_static.vva)
cannot extend the result to `'static`. A result with an
[independent lifetime](../tests/conformance/trait_regions/forward_separate.vva)
keeps its own input origins. The limit follows a [closure result](../tests/conformance/trait_regions/forward_view_closure.vva)
through each call. Returning a [literal through the closure](../tests/conformance/trait_regions/reject_forward_view_closure.vva)
does not restore its static lifetime. Forwarding requires identifiable regions for
each result view and does not cover views behind another reference.

A function item such as [`let f = read::<T>`](../tests/conformance/trait_regions/forward_item_before.vva)
can pass on the same fixed bound. Every call through the item must supply
arguments that live long enough, even [after a direct call](../tests/conformance/trait_regions/forward_item_after.vva)
or [through a reference](../tests/conformance/trait_regions/forward_item_borrow.vva).
An [unrelated input](../tests/conformance/trait_regions/reject_forward_item_borrow.vva)
still fails. A [returned view](../tests/conformance/trait_regions/forward_item_view.vva)
keeps the same [lifetime limit](../tests/conformance/trait_regions/reject_forward_item_view.vva).
This form requires the enclosing generic bound. Conversion to an erased
callable and use as an argument to a callable bound are outside this form.

A [recursive call](../tests/conformance/trait_regions/recursive_fixed.vva)
that uses its own fixed bound must respect the same lifetime. A borrow of a
[local vector](../tests/conformance/trait_regions/reject_recursive_fixed.vva)
is too short, including with [explicit type arguments](../tests/conformance/trait_regions/reject_recursive_where.vva)
or inside a [record](../tests/conformance/trait_regions/reject_recursive_record.vva).
A [higher-ranked bound](../tests/conformance/trait_regions/recursive_fresh.vva)
allows a fresh borrow on each call.

An implementation may quantify its reference argument independently of its
receiver, as in `impl<'a, 'b> Compare<&'b [u8]> for &'a [u8]`. The same
implementation can prove either a fresh or a fixed application. A static
implementation proves the static application alone. An unconstrained type
parameter used only in the corresponding impl argument also permits every
input region. Fixed arguments consumed by trait calls still need their
ordinary reference origins to outlive the selected region. Both execution
routes run the resulting ordinary checked calls.

A struct or enum receiver can also carry [independent lifetimes](../tests/conformance/trait_regions/receiver_index.vva),
as in `impl<'a> Index<&Spot> for View<'a>`. Write each receiver lifetime
as `'_` or as a separate implementation parameter used once in the header.
The receiver can take a [value holding a view](../tests/conformance/trait_regions/receiver_record.vva)
under the same rule. A reference returned by indexing can outlive the key
but [must keep the receiver alive](../tests/conformance/trait_regions/reject_receiver_owner.vva).
Sharing the key's lifetime with [any receiver parameter](../tests/conformance/trait_regions/reject_receiver_tie.vva)
or [requiring the key to outlive the receiver's data](../tests/conformance/trait_regions/reject_receiver_bound.vva)
does not establish independence.

A call by the trait's path, such as `Trait::member(x, &key)` or
`<T as Trait<&'q X>>::member(x, key)`, finds the bound
[as a method call does](../tests/conformance/trait_paths/bound_reference_argument.vva).
An argument without a written lifetime takes the one of the bound, and
[a shorter reference is refused](../tests/conformance/trait_paths/reject_bound_reference_path.vva).

An argument of an implementation may also be a value that holds views, as in
`impl<'a> From<Line<'a>> for Size`, `From<Option<&str>>` or `Take<&Vec<&str>>`
([cases](../tests/conformance/trait_regions/holder_argument.vva)). Types do not record
lifetimes, so the implementation has to hold for every choice of them: each is
omitted, or is a parameter of the implementation that stands once in its header.
This excludes a [static](../tests/conformance/trait_regions/reject_holder_static.vva)
or [repeated](../tests/conformance/trait_regions/reject_holder_repeated.vva)
lifetime and one shared with the
[receiver](../tests/conformance/trait_regions/reject_holder_receiver.vva).
Leaving the lifetime out of a qualified call such as
[`<Size as From<&str>>::from(text)`](../tests/conformance/trait_regions/qualified_open_reference.vva)
selects no implementation that needs a static argument.

A function bound such as `V: Visitor<Item<'a>>` can name a
[struct](../tests/conformance/trait_regions/record_input.vva) or an
[enum](../tests/conformance/trait_regions/enum_input.vva) with one lifetime
parameter and no other parameters. The method takes the value directly.
Every view it carries must be shared and name that lifetime. At the call,
each source must live for `'a`, including the source of a
[second field](../tests/conformance/trait_regions/reject_record_second.vva)
or an [element of a vector](../tests/conformance/trait_regions/reject_enum_item.vva).
A [local borrow](../tests/conformance/trait_regions/reject_record_local.vva)
cannot supply it. Views behind another reference, hidden in cells or stored
through a recursive path remain unsupported in this form.

A [constructor](../tests/conformance/trait_regions/borrowed_constructor.vva)
such as `impl<'a> From<&'a str> for Rec<'a>` can tie its single reference
input to the one lifetime of its struct or enum result. Each required method
takes that input alone and returns `Self`. The result keeps its source
borrowed, including through `into()`. A fixed `Rec<'a>` cannot thereby
[accept every input lifetime](../tests/conformance/trait_regions/constructor_not_fresh.vva).

A required, nongeneric method can use a regional argument once as a direct
input. A [collection method](../tests/conformance/iterator_sum/collect_borrowed.vva)
can instead take a generic iterator or iterable by value, with the argument as
its sole `Item` equality. It either returns `Self` or takes `&mut self` and returns
unit. The implementation quantifies the item lifetime separately from the
receiver and [uses it in the equality](../tests/conformance/iterator_sum/reject_extend_borrowed_region.vva).
A [function bound](../tests/conformance/iterator_sum/collect_borrowed_bound.vva)
can fix the item to a named input region or to `'static`. Loans carried into
the iterable must [outlive that region](../tests/conformance/iterator_sum/reject_collect_borrowed_short.vva).
An [extension through a mutable parameter](../tests/conformance/iterator_sum/extend_borrowed_bound.vva)
may keep those loans. The caller must [retain their sources](../tests/conformance/iterator_sum/reject_extend_borrowed_escape.vva).
For a generic helper with an unnamed item region, this check covers every input.
An [abstract iterator](../tests/conformance/iterator_sum/collect_borrowed_iter.vva)
must name the [same region](../tests/conformance/iterator_sum/reject_collect_borrowed_iter.vva)
in its `Item` equality.

The standard `Add` contract permits an associated `Output`
with a checked return origin; `AddAssign` returns unit. `Index` can take a
reference too, as in `impl Index<&Key> for Shelf`: the view it returns borrows the
receiver, not the key ([case](../tests/conformance/operator_traits/index_reference_argument.vva)).
An element that is written or borrowed exclusively goes through `IndexMut`, which borrows
the receiver before it evaluates the key ([case](../tests/conformance/operator_traits/index_mut.vva),
[refusal](../tests/conformance/operator_traits/reject_index_mut_receiver_read.vva)). It can
take fewer keys than `Index`, such as only `&'static Key`
([case](../tests/conformance/operator_traits/index_mut_static_key.vva)). A bound on
`IndexMut` with a reference key has to hold for every lifetime, `for<'k> IndexMut<&'k Key>`.
An implementation may fix a plain associated type independently of the input
region, as in the error of a slice conversion. A [borrowed error](../tests/conformance/trait_regions/reject_region_error.vva)
that needs the input region remains unsupported. Supertraits, implementation prerequisites
requiring region substitution, tied implementation receiver regions, nested binders or a binder shared by several arguments,
and higher-ranked outlives predicates remain located refusals.
[Regional trait cases](../tests/conformance/trait_regions).

### Traits for borrowed types

A trait can name lifetimes, and an implementation can target a borrowed type:
`&'a str`, `&'a [T]`, `&'a T`, `&'a mut T` or a struct that holds one.

```rust
trait Cell<'a>: Sized { fn read(cell: &'a str) -> Option<Self>; }
impl<'a> Cell<'a> for &'a str { fn read(cell: &'a str) -> Option<&'a str> { Some(cell) } }
impl<'a> Cell<'a> for u64 { fn read(cell: &'a str) -> Option<u64> { cell.parse().ok() } }

fn first<'a, T: Cell<'a>>(line: &'a str) -> Option<T> { T::read(line.split(',').next()?) }
```

Such implementations serve direct calls, generic bounds, supertraits and
[field reflection](#field-reflection), so a record can keep `&str` fields.
The [trades program](../examples/programs/trades.vva) reads one.

Lifetimes never choose an implementation. Two that differ only in lifetimes
overlap, as do `&T` and `&str`, or `T` and any reference.

The signatures of a method in a trait and in its implementation are compared for
what they promise, after omitted lifetimes are filled in. `fn put(&mut self, s: &str)`
implements `fn put<'a>(&mut self, s: &'a str)`, and the reverse
([cases](../tests/conformance/trait_resolution/elided_method.vva)). The implementation
must accept every input that the trait accepts, and its result must live at least as
long as the trait says. One choice of its own lifetimes has to fit all of that at once
([valid](../tests/conformance/trait_resolution/elided_choice.vva),
[a longer input](../tests/conformance/trait_resolution/reject_elided_static.vva),
[another input returned](../tests/conformance/trait_resolution/reject_elided_order.vva),
[a formatter tied to the implementation](../tests/conformance/trait_resolution/reject_formatter_header.vva)).
A type such as `&'a &'b str` also says that `'b` outlives `'a`. The implementation may
use that only where the trait's signature says it too
([valid](../tests/conformance/trait_resolution/elided_implied.vva),
[refusal](../tests/conformance/trait_resolution/reject_elided_implied.vva)).
A member of a supertrait stands for what its implementation for the type gives it
([valid](../tests/conformance/trait_resolution/supertrait_member_method.vva),
[refusal](../tests/conformance/trait_resolution/reject_supertrait_member_result.vva)).

For a declared trait, the method comparison tracks the object's lifetime separately
from the lifetime of the reference. In `&'a dyn Shape` the object bound defaults to `'a`
unless the trait or a parent requires `'static`. In `type Target = dyn Shape` the
object bound defaults to `'static`, even in `&'a Self::Target`. A
[`Deref` implementation](../tests/conformance/trait_resolution/reject_object_deref.vva)
must keep that promise. [A longer result or a less demanding shared input](../tests/conformance/trait_resolution/object_bounds.vva)
can fit. [An exclusive reference](../tests/conformance/trait_resolution/reject_object_input_mut.vva)
requires the same object bound in both signatures.

Where the trait promises a `dyn FnMut(&'a str)`, the implementation cannot ask for a `dyn FnMut(&str)`, which
takes every text; the other direction is allowed behind a shared reference or a `Box`
([valid](../tests/conformance/trait_resolution/callable_lifetimes.vva),
[refusal](../tests/conformance/trait_resolution/reject_callable_lifetime.vva)).

A lifetime that a bound mentions, or that only the result does, is chosen by the caller. Both
methods need the same number of those, and they are paired in their order, as in Rust
([refusal](../tests/conformance/trait_resolution/reject_early_lifetime.vva)); any other lifetime
parameter can be left out. With that pairing each bound of the implementation's method has to be a
bound that the trait gives, or one of its supertraits, with the same lifetimes: `X: Put<'b>` does not
follow from `X: Put<'a>` ([valid](../tests/conformance/trait_resolution/bound_lifetimes.vva),
[refusal](../tests/conformance/trait_resolution/reject_bound_lifetime.vva),
[a callable](../tests/conformance/trait_resolution/reject_bound_callable.vva)). The lifetimes of a
bound that no given one names, such as `where V<'b>: Get<'a>` on a written type, are not compared.

In a generic body `T: Cell<'a>` means that a `T` built through the bound may
borrow for `'a`. A call through the bound therefore needs an argument that
lives for `'a`, and a local does not. The caller's value keeps the loan
through returns, containers, closures, `par` arms and stores behind `&mut`.
A closure parameter without a written type takes the lifetime that its use
needs, also through `trim` or a subrange. A generic body that hands a closure a
value that is too short is reported only where a borrowing type is supplied.
The result of a call through the bound lasts for the lifetimes the bound names,
so it [cannot be returned under another](../tests/conformance/trait_paths/reject_result_other.vva),
even in a function that nothing calls. Through a closure, `let g = || t.one(); g()`,
that is reported only where the function is used. An implementation must
[agree with its supertrait's](../tests/conformance/trait_paths/reject_supertrait.vva)
on the lifetime, also when it is
[written as `where Self: Trait<'a>`](../tests/conformance/trait_paths/reject_where_supertrait.vva).
Not every disagreement is reported at the implementation: not for a supertrait with
type parameters, nor where only a bound or an array length relates the two. A call that would read a dead value
through one is still refused.

The lifetimes in the signature are the contract of such a call:

- A result of type `T` borrows only from arguments whose lifetime a `T` can
  hold: one that `T: Cell<'a>` names, one that outlives it, or one that another
  bound of `T` mentions. For example, in a [nested collection](../tests/conformance/borrowed_calls/nested_collect.vva)
  the implementation of `FromIterator<T>` for `Vec<T>` ties the elements to the
  items. A plan of indices can end first unless the items
  [borrow the indices](../tests/conformance/borrowed_calls/reject_nested_collect.vva).
  The caller names `T` before the call, so an omitted
  lifetime, as in `&self` or `at: &mut usize`, is never part of it. A body that
  reaches its result through a callback can be less precise. The inputs it
  reports then stay borrowed, too.
- A parser passed as `&mut P<'a>` may afterwards hold any shared view that lives
  for `'a`. Every argument that carries `'a` therefore stays borrowed for `'a`.
  A parser stored behind a parameter must be declared for exactly `'a`.
  An exclusive view inside it (`P<'a>` with a `&'a mut` field) is still refused.
- A compile-time type such as `Row<'a>` may omit the function's own lifetimes.
  The body then decides which inputs its views come from.

An input keeps its place in the contract if its type hides views: a trait
object, a callable, or a cell that stores a reference.
[Accepted, refused and forged cases](../tests/conformance/borrowed_calls/).

A dot call tries the receiver type, then `&`, then `&mut`, and repeats this
after each dereference. An implementation for `&T` thus wins over one for
`T` when a by-value method is called on a reference, also when its header
[names `&T` by an alias](../tests/conformance/trait_resolution/header_alias.vva). A `&mut` receiver taken by
value is reborrowed, so it stays usable. Two traits at the same step are
ambiguous (`E_TRAIT`). All implementations of one trait for one type are
[one candidate](../tests/conformance/method_forms/one_trait_twice.vva): with `Score<usize>` and `Score<u16>`
for `S`, the arguments and the result of `s.score(2u16)` tell which is meant. If they fit none, the call
[is refused](../tests/conformance/method_forms/reject_one_trait_twice.vva); it does not go on to another trait.
Inside an item whose bounds state the trait for the receiver, as `where W<T>: Put<u64>`, that bound
[tells the argument](../tests/conformance/method_forms/stated_bound.vva) before the call does, and another argument
[is an error](../tests/conformance/method_forms/reject_stated_bound.vva). A bound without a type parameter tells nothing.
On a number without a type yet, the one visible trait with the method is a bound on the number: its implementations
[tell the type](../tests/conformance/method_forms/untyped_number.vva), as in `1.into()`. If several can apply the number
[becomes i32 or f64](../tests/conformance/method_forms/reject_untyped_number.vva).
An implementation for a `&'static` argument beside another one is not found this way: call it by its path.

The same steps decide when a type and a trait both have a method of that name:
the receiver's own type, then `&T`, then `&mut T`, then the same after each
dereference. The type's own method wins only within one step. A trait's
`count(self)` therefore comes before the type's own `count(&self)` on a value.
Inside a trait, `self` has the methods of that trait and its supertraits, and an
iterator's only if a supertrait makes it one. The bounds of a type parameter are tried
[by the same steps](../tests/conformance/method_forms/earlier_parent_form.vva).
They count as the parameter's own methods. The bounds of an opaque result or of an associated
type do not: another trait's method [in the same form](../tests/conformance/method_forms/reject_opaque_tie.vva)
makes the call ambiguous, and [an earlier form](../tests/conformance/method_forms/opaque_forms.vva) is taken.
The methods of `Ord` and `PartialOrd` follow [the same rule](../tests/conformance/method_forms/order_forms.vva):
they are a parameter's own where a bound gives them, and on any other type a tie with another trait's `cmp`
[is refused](../tests/conformance/method_forms/reject_order_tie.vva).
A method that a trait [only provides](../tests/conformance/method_forms/reject_provided_comparison_tie.vva) counts too.
[Cases](../tests/conformance/method_forms).

A `Box<T>` is one such dereference: a method that the box does not have itself
is looked up on `T`, as if the call were `(*b).m()`. A box has `clone`, `eq` and
the comparisons only if its contents do, and an `Rc` has the comparisons only then
([case](../tests/conformance/box_receivers/contents_builtin.vva)). A `self` method consumes the
box and a `&mut self` method needs a `mut` box. `as_ref` and `as_mut` borrow the
contents. The contents belong to the local that owns the box, so a loan of them ends
before it is released ([case](../tests/conformance/box_receivers/stored_view.vva)). A box of an iterator is an iterator, and a box displays as its contents.
`b[i]` indexes the contents, unless the program implements `Index` for that box
or reference. Generic code chooses from its declared bounds, and every instance keeps that choice.
[Cases](../tests/conformance/box_receivers).

A type with a `Deref` implementation is another such step: a method that it does
not have itself is looked up on its `Target`, and so on along the chain. The
nearest type that has the method wins silently, as in Rust, so a wrapper that
later gains a method of that name takes the call over. The step is an ordinary
call of `deref`. It becomes `deref_mut` once the chosen method needs the target
exclusively. If the type then has no `DerefMut`, that is an error at the call, not
a reason to choose another method. A `self` method needs a `Copy` target. Generic
code steps through `T: Deref` and every instance keeps that choice. A chain that
returns to a type ends there, and one longer than 32 steps is `E_TYPE`.
`String`, `Vec` and arrays reach a program's implementation for `str` or `[T]`
the same way. An exclusive method on `str` is refused, because `&mut str` has no
representation. An index and a range [follow `Deref` too](../tests/conformance/deref_methods/index_target.vva)
where the type has no `Index` of its own, except in generic code on a type parameter. Other
operators do not.

A field is looked up on the same chain: `w.f` is the field of the nearest type that
has one of this name which the code may see
([reads](../tests/conformance/deref_methods/field_read.vva)). A write, `w.f = x`,
`*w = x` or `*w += x`, calls `deref_mut` once, after the new value
([writes](../tests/conformance/deref_methods/target_write.vva)). Each call borrows the
whole owner, so two fields behind `deref_mut` cannot be borrowed exclusively at once.
[Cases](../tests/conformance/deref_methods).

A build with `--index` keeps the method that each call of the program chose. The
next one names, as `VALVALIA_METHOD_CHANGED` on standard error, every call that
now chooses another although its text and the type of its receiver are the same.
The record belongs to one compiler: the first build after a compiler update
reports nothing.

Located refusals include `'static` as a trait lifetime argument, bounds between
trait lifetimes, `for<'x> T: Cell<'x>`, two applications of one trait to one
parameter, and `dyn` and returned `impl Trait` with a trait lifetime.

A [borrowed conversion](../tests/conformance/trait_regions/borrowed_constructor.vva)
can keep the input's lifetime in the result. For owned results,
[text converts by `into`](../tests/conformance/trait_paths/text_into.vva)
to `String` from `&str`, `&String` and `char`, and to `Vec<u8>` from `&str` and `String`.
A by-value method of a trait that every type implements, such as `into`,
[takes a reference itself](../tests/conformance/trait_paths/into_receiver.vva) and
[not what it points to](../tests/conformance/trait_paths/reject_into_reference.vva).
[Borrowed implementation cases](../tests/conformance/borrowed_impls).

Named lifetime predicates such as `where 'long: 'short + 'other` on free
functions and inherent methods use the same region edges as inline lifetime
bounds. A method may name a lifetime declared by its enclosing impl. Both sides
must name declarations in that scope; the relationship retains its direction
and applies during unused-body checking and at calls. Queries show the written
relationship and exact lifetime declaration references; checked body edits and
function renames retain it. Inline bounds use the same declared names, with
enclosing impl bounds checked in their own scope. Directed return-origin
selection is limited to free functions and inherent methods; trait methods
retain exact lifetime-label agreement. Paired trait methods with inline
lifetime bounds must declare identical directed edges after method-local names
are paired by generic position; adding or dropping an edge rejects. Bounds
involving an enclosing lifetime remain located refusals until owner substitution
is implemented.
Ordinary results preserve invariance through mutable storage. An opaque result
lifetime instead requires its hidden references to outlive that lifetime,
without equating their stored lifetimes to it. Trait-method and implementation-header lifetime
predicates, anonymous or static lifetime predicates and higher-ranked
outlives predicates remain located refusals. No IR, independent
checker or runtime rule is added. These edges also apply to const-qualified
functions with mixed lifetime, type and builtin-usize constant parameters, and
to borrowed `T: ?Sized` referents. They preserve distinct opaque constant
captures and mutable-storage invariance.
[Lifetime where cases](../tests/conformance/pass/outlives_where_outer_impl.vva)
and [const-array opaque case](../tests/conformance/pass/outlives_const_array_opaque.vva).

### Named type-outlives bounds

Free functions and inherent methods admit named bounds such as
`where T: Clone + 'a` and inline `T: 'a`, including several bounds on one
parameter. The subject is the function's own type parameter; the lifetime may
belong to that function or its enclosing inherent implementation. Declaration
scope and directed lifetime edges are retained. For example, `T: 'long` and
`'long: 'short` establish `T: 'short`, without establishing the reverse edge.

An abstract type may contain borrowed data even when its temporary definition
layout has no fields. An opaque result with a lifetime bound therefore checks
all captured type dependencies, including dependencies inside owned structures,
enum alternatives, arrays and containers. It checks unused generic definitions
as well as concrete calls. Forwarding another opaque result retains its verified
hidden storage and declared type dependencies. Direct well-formed
`&'a T` and `&'a mut T` inputs imply `T: 'a`; an output annotation creates
no such assumption.

At calls, fixed callable input regions constrain the callee's type-outlives
obligations. Actual reference leaves must satisfy those regions, while an
abstract caller type needs an established bound. A fresh, unconstrained callee
lifetime may be chosen for that call. Existing reference-origin and mutable
storage checks continue to apply independently of the whole-type proof.
The [capture case](../tests/conformance/pass/type_outlives_capture.vva) and
[parser buffer case](../tests/conformance/pass/type_outlives_parser_fill.vva)
exercise these contracts on both engines. A later opaque-callable use can also
supply the producer's input type argument while the written slice parameter
retains its ordinary coercion and borrow contract.

A bound that the types of the signature imply asks nothing new of a caller and
[can be written anywhere](../tests/conformance/implied_outlives/bound.vva), as in
`fn one<'a, T: 'a>(x: &'a T) -> &'a T`; the result
[borrows as it does without it](../tests/conformance/implied_outlives/reject_bound.vva).

`T: 'static` may stand on the parameters of a function, of a method, also in a trait,
and of an inherent implementation, as in
[`fn on<F: Fn(i64) -> i64 + 'static>`](../tests/conformance/static_bounds/callbacks.vva). Each view in an
argument must come from static data, and an abstract type needs the same bound
([values](../tests/conformance/static_bounds/arguments.vva),
[local](../tests/conformance/static_bounds/reject_local.vva),
[no bound](../tests/conformance/static_bounds/reject_unbounded.vva)), also where the
[result holds no view](../tests/conformance/static_bounds/reject_unused_view.vva). A function used as a value
[takes no views](../tests/conformance/static_bounds/reject_item.vva) there. The views are followed
in values: an empty one, as `None::<&'a str>`, passes where Rust refuses its type.
A call whose arguments [do not show the views](../tests/conformance/static_bounds/reject_absent.vva) of `T` is refused,
also where Rust shortens a static result.
An implementation's method repeats the bound of its trait's.

A struct or an enum may [declare `T: 'static`](../tests/conformance/static_bounds/headers.vva) too. A signature or an
implementation header that names the type has the bound from it. A
[field](../tests/conformance/static_bounds/reject_header_field.vva) or an
[associated type](../tests/conformance/static_bounds/reject_header_associated.vva) repeats it.
[An implementation of a trait](../tests/conformance/static_bounds/implementations.vva) may declare it, which does not
change what a call selects; for `Drop` and the marker traits the type must declare it. Such a type or implementation takes
[no argument with views](../tests/conformance/static_bounds/reject_header_view.vva), also none with static ones,
which Rust accepts.

[`trait Named: 'static`](../tests/conformance/static_bounds/traits.vva) gives the bound to each type that has the trait.
An implementation of it is for a type
[without references or lifetimes](../tests/conformance/static_bounds/reject_trait_view.vva), whose
[parameters are 'static](../tests/conformance/static_bounds/reject_trait_parameter.vva).

`Box<dyn Trait>` in a signature, a field or an alias means `dyn Trait + 'static`, so an object made from a `T` needs
`T: 'static` where it reaches one: as a [result](../tests/conformance/static_bounds/reject_object_result.vva), an
[argument](../tests/conformance/static_bounds/reject_object_argument.vva), a
[field](../tests/conformance/static_bounds/reject_object_field.vva) or an element
[pushed to a parameter](../tests/conformance/static_bounds/reject_object_push.vva). The same holds for a
[boxed closure](../tests/conformance/static_bounds/reject_object_closure.vva) that owns a `T`,
for an object that a closure [takes from an iterator](../tests/conformance/static_bounds/reject_object_consumed.vva) and
for the items that [extend a vector](../tests/conformance/static_bounds/reject_object_extended.vva). An object that stays in the
function [needs no bound](../tests/conformance/static_bounds/objects.vva), nor does one that a closure
[only reads or consumes](../tests/conformance/static_bounds/objects_closures.vva). `Rc<dyn Trait>` [asks for none](#shared-ownership).

This subset does not admit type-outlives bounds on alias headers,
[associated types](../tests/conformance/fail/type_outlives_static_boundary.vva), associated family parameters or
nonparameter where targets, nor named ones on nominal, trait or trait implementation headers and trait methods. Anonymous type-outlives bounds remain
located refusals. For a bound that the signature does not imply, written regions in
nominal arguments, function-pointer inputs, invariant nested input storage and
[ordinary result lifetimes](../tests/conformance/fail/type_outlives_result_boundary.vva)
also remain located boundaries: those forms
need caller-region instantiation. Direct outer reference inputs and direct
opaque result lifetime bounds use the proven contracts above. Opaque callable
outputs supplied by stored views still require a source contract for those
views.

Fixed callable inputs may retain loans independently of their result or callable
destruction. Effects track source roots; descendant access requires checked
result selectors, not mere source overlap. Shared stored-descriptor access retains
the exact holder and suspends its parent reborrow. Repeated calls revoke obsolete
overlapping permissions; branches union possible effects and retain only justified
permissions. Loop replay also tracks growing effects, shared view origins and
the loss of exactness when a loop advances a view (`rest = &mut rest[2..]`).

Named local lifetimes check even in unused/lifetime-only definitions, including
delayed initialization, patterns, aliases, fields, replacement and later Some after
None. Loans persist across moving/dropping/replacing descriptors; checked current
holders/descendants retain permissions. Elided annotations allow shorter reborrows;
undeclared names reject even in dead source. Storage annotations constrain earlier
and later contents through exact transfer identities and backward requirements,
then a private verifier checks reachable stores. For a local `Vec<&'a str>`,
the reference must outlive `'a` on [push](../tests/conformance/declared_lifetimes/reject_local_push.vva),
[indexed assignment](../tests/conformance/declared_lifetimes/reject_local_index.vva)
and writes through an [alias](../tests/conformance/declared_lifetimes/reject_local_alias.vva)
or [helper](../tests/conformance/declared_lifetimes/reject_local_call.vva).
The same rule covers [map keys](../tests/conformance/declared_lifetimes/reject_local_key.vva).
When a write through [a mutable iterator or a split slice](../tests/conformance/declared_lifetimes/bounded_stores.vva)
can reach several slots, the shared reference must satisfy the lifetime of
every possible destination. A short reference is refused through either
[the iterator](../tests/conformance/declared_lifetimes/reject_iter_store.vva)
or [the split](../tests/conformance/declared_lifetimes/reject_split_store.vva).
A lifetime declared for a view inside [records that a container refers to](../tests/conformance/declared_lifetimes/stored_records.vva)
is asked of every record the container can name, also of one [pushed later](../tests/conformance/declared_lifetimes/reject_record_push.vva).
All elements of a sequence have one region, so a lifetime declared for `&rows[0]` is asked of [every element](../tests/conformance/declared_lifetimes/reject_element.vva).
A store through a reference that a call returned, as `rows.get_mut(0)`, or [by a closure](../tests/conformance/declared_lifetimes/reject_closure_push.vva)
is one into [the storage it was made from](../tests/conformance/declared_lifetimes/returned_storage.vva),
and [a shorter region is refused there](../tests/conformance/declared_lifetimes/reject_get_mut.vva).
An exclusive reference that [moves to another name](../tests/conformance/declared_lifetimes/moved_reference.vva), as in `let next = rows` or `for slot in rows`,
keeps [the regions behind it](../tests/conformance/declared_lifetimes/reject_moved_reference.vva).
Moving the vector into a [fresh binding](../tests/conformance/declared_lifetimes/local_stores.vva)
can shorten its element lifetime. These observations only restrict.

Typed views retain their visible leaf regions separately from referent origins.
Shared descriptor views may shorten access without shortening the original;
nested mutable views preserve invariance and constrain stored descriptors too.
Requirements follow checked transfers, constructors, exact result selectors, named/
input-tied outputs and fixed callable inputs. Fresh reborrows prove their issuing
chain; moving/copying a descriptor retains its original contract.
Finite projection cycles use a visited worklist; bounded result projections,
growing recursive equations and explicit generic arguments with named reference
regions (including concrete aliases, calls, constructors and patterns) remain
E_UNSUPPORTED pending type-instantiation contracts. Infer the arguments or use
elided reference arguments where sufficient. Borrowed slice elements with named
reference leaves need a collection inventory and remain unsupported.

Annotation metadata uses the compiling body's actual local/projection/instruction
identities. Probes publish none. Closure bodies may require regions for exact
capture leaves; each construction proves them from actual sources, and capture
remapping transforms metadata too. Concrete type equality grants no region.
Private annotations cannot be declared in text IR or change its acceptance/meaning.

Closures lower to environment structs plus ordinary functions. Body operations
select captures by source binding identity/order, including disjoint fields.
A use that only inspects its operand borrows the capture: comparison, `match`,
destructuring and struct update move only what they bind or copy out
([cases](../tests/conformance/pass/closure_captures_inspected.vva)).
Owned captures move; shared/mutable captures use loans; unique immutable access to
a captured mutable-reference descriptor retains exclusivity. Capture destruction
uses capture order, with projections of one root in field order. Last-use cleanup
may end reference captures while owned captures retain lexical destruction.

A closure literal passed directly to a parameter or field whose only callable bound
is `FnOnce` is an `FnOnce` closure, as in Rust: its call drops what it captured, and
a second call moves it unless it is `Copy`. A block passes the bound to its tail. A
closure first bound to a name, or returned by another call or branch, keeps the kind
its body needs. An `FnMut` bound does not raise a closure that only reads.

Fn/FnMut/FnOnce choose shared/mutable/consuming calls statically. Rigid bounds and
specialization retain that selection. Callable equations can infer inputs/results,
including result-only generic parameters, but grant no origins; signatures still
validate. Contextual/inferred parameters, irrefutable patterns, nested closures
and borrowed adapters work. Environments have ordinary Copy/cleanup rules.

For a [closure stored in a record or tuple struct](../tests/conformance/closure_values/stored_bound.vva),
a later generic call can supply scalar or nongeneric nominal parameter types
and constrain a numeric result before defaulting. The receiver and trait must
identify one implementation whose callable bound supplies those types.
When the body fixes the result constructor, as in
[`None` or `Vec::new()`](../tests/conformance/closure_values/stored_results.vva),
the same bound can fill in missing types inside records, enums, vectors and
tuples. These can include tuples and containers of values, as in
`Vec<(u8, bool)>`. Inference stops at references and types with lifetime
parameters. The later call cannot
[resolve an earlier method call](../tests/conformance/closure_values/reject_stored_result_lookup.vva)
on an unknown element or
[make an inferred input lifetime fresh](../tests/conformance/closure_values/reject_stored_result_region.vva).
A [written numeric input](../tests/conformance/closure_values/stored_input.vva)
can also fix the type of an unsuffixed number at the call when the bound takes
a type parameter directly or by reference. A [second, untyped reference input](../tests/conformance/closure_values/reject_stored_input.vva)
still needs an explicit reference annotation.
This leaves the [closure’s capture kind](../tests/conformance/closure_values/stored_once.vva)
unchanged. The call cannot [introduce a fresh input lifetime](../tests/conformance/closure_values/reject_stored_region.vva)
even when the [body constrains the input to a reference](../tests/conformance/closure_values/reject_stored_body_region.vva).
It cannot [resolve an earlier field lookup](../tests/conformance/closure_values/reject_stored_lookup.vva)
on an unknown parameter. A [mutating closure](../tests/conformance/closure_values/reject_stored_capture.vva)
still fails an `Fn` requirement.

Inferred return types constrain shape without granting reborrows: returning a
captured mutable reference consumes it and requires FnOnce, through constructors,
tuples, branches, loop breaks and explicit returns. Declared outputs retain
coercion behavior; inferred struct-update bases only supply equations.
Partial return annotations need per-position coercion evidence, and contextual
FnOnce demands do not yet authorize captured escaping reborrows.
Unique visible compatible method headers can provide conditional closure equations;
primitive inventory precedes competing traits, but full selection still checks.
Ambiguous/incomplete domains supply none; structural patterns wait for reference shape.

Shared/mutable calls never lend owned environment storage. Results come from
captured reference origins, arguments or static storage, with per-leaf contracts.
A closure with a [written shared static result](../tests/conformance/closure_values/static_result.vva)
must return a view of static storage on every path, including when the caller
uses the result immediately.
An [inline closure](../tests/conformance/static_fields/closure_input.vva) passed
to a generic function with a single unary callable bound can store a shared
input as static when every matching argument supplies a literal or a declared
static view. The input can be inferred, elided or explicitly static. A
[second producer](../tests/conformance/static_fields/reject_closure_producer.vva)
can constrain the same type and falls outside this rule. The
[other variant](../tests/conformance/static_fields/reject_closure_input.vva)
cannot establish the input lifetime, and an
[unused argument](../tests/conformance/static_fields/reject_closure_sibling.vva)
of the same parameter type constrains it too.
Checked body observations may narrow candidate origins, followed by full independent
IR checking; they grant no authority. Disjoint mutable outputs stay disjoint, and
shared results may outlive reference-only environments while owners live.
Generic/associated result families can refine similarly: acyclic callees first,
recursive groups conservatively. This does not prove unused generic hidden effects.
Implicit capture of stored views in opaque generic results and dynamic lending callables remain unfinished.
Only borrowed_closure_escape remains pending. In addition to isolated processes
and owned messages, [paired calls](#paired-calls) can share checked loans
for the duration of a join. On Linux x86-64 the granted width is a ceiling
including the caller. This ceiling limits running arms, and Linux can briefly
count exiting siblings as extra tasks, which matters under a strict task limit.
The native runtime uses at most 256 threads to bound allocator work. Profiling
uses one thread. If a sibling cannot start, the caller executes both arms in order.

## Source library

| Facility | Source behavior and lowering | Limit or rewrite |
| --- | --- | --- |
| Text/String | Literals are immutable module-long UTF-8 views; str is unsized and shared. len counts bytes; is_empty/as_bytes/to_string preserve origins. String owns one checked [text](ir.md#owned-text); Clone/clone_from copy it, and clone_from reuses the target's capacity; equality compares length/bytes. | Bare/mutable text rejects. String offers its str methods (parse, split, trim, chars, ...) directly, borrowing as text.as_str() does. as_str, Deref and as_bytes take constant time; only from_utf8 validates. |
| str::from_utf8 | Checked runtime validation returns source Result<&str, Utf8Error>, borrowing original bytes. Utf8Error has valid_up_to and error_len, and String::from_utf8 keeps it in FromUtf8Error with the bytes. Debug and Display print as in Rust. | No unchecked conversion. |
| Text methods | Prefix/suffix, contains/find/rfind, ASCII case/comparison, repeat/replace, bytes/chars, LF/CRLF lines, strip_prefix/strip_suffix, split_once/rsplit_once, split, rsplit, splitn and rsplitn (including empty patterns), split_terminator/rsplit_terminator, matches/rmatches, match_indices/rmatch_indices, replacen, escape_default, is_char_boundary, floor_char_boundary/ceil_char_boundary, trim_matches/trim_start_matches/trim_end_matches. `trim`, `trim_start`, `trim_end` and `split_whitespace` use Unicode White_Space, as `char::is_whitespace` and Rust do. `str::split_ascii_whitespace` borrows nonempty UTF-8 words from either end and splits only on bytes 9, 10, 12, 13 and 32. A needle is text, a char, an array or slice of chars (any one of them), or a function or closure from `char` to `bool` that sees each char once per search ([cases](../tests/conformance/text_patterns/)). `String::extend` takes the characters, text or strings that it collects. `lines`, `split_whitespace` and a `split` whose needle matches single chars also run from the end ([cases](../tests/conformance/library_slice4/text_both_ends.vva)). `String::drain` is eager, as `Vec::drain` is. `parse` also reads bool and char, with Rust's error text ([from the end](../tests/conformance/library_slice4/text_from_end.vva), [decoding](../tests/conformance/library_slice4/text_decoding.vva)). Integer decimal parse covers twelve types with validity/range checks; `ParseIntError` (also `std::num`) has Rust's `kind()`, `IntErrorKind`, Display text and derived Debug. An owned String offers the views in this column directly; each result borrows the String exactly as the `value.as_str()` form would. | `to_uppercase` and `to_lowercase` apply the full Unicode 17.0.0 mappings, with expansions and the final sigma rule. `get` takes any usize byte range and returns None off a boundary; `String::from_utf16` and `from_utf16_lossy`, `encode_utf16`, `split_inclusive`, `split_terminator` and `String::replace_range` follow Rust. Locale-specific casing is unsupported. The [`str` methods](../tests/conformance/library_slice4/text_trim_ascii.vva) `trim_ascii`, `trim_ascii_start` and `trim_ascii_end` strip only bytes 9, 10, 12, 13 and 32. Use `value.as_str()` on a String for these methods. The free function `std::str::trim_ascii(value)` also strips vertical tab (11). Both preserve Unicode spaces. Borrowed iterators retain owners. |
| Named comparison | `partial_cmp` on every type with `<` and `==` returns None when neither value is less, greater or equal, as with NaN ([cases](../tests/conformance/library_slice4/partial_comparison.vva)). `cmp` also compares unsized text. | A `&&T` argument does not coerce to `&T`, so `iter().max_by(\|a, b\| a.partial_cmp(b).unwrap())` refuses; use `.iter().copied()` or `sort_by`. |
| Character helpers | UTF-8/UTF-16 lengths, ASCII predicates/case, Unicode whitespace/control, is_alphabetic/is_numeric/is_alphanumeric/is_lowercase/is_uppercase and to_uppercase/to_lowercase (iterators of one to three scalars) from Unicode 17.0.0 tables, to_digit, is_digit, `char::from_digit` and to_string. `char::MAX`, `MIN` and `REPLACEMENT_CHARACTER` are constants. `eq_ignore_ascii_case` and `make_ascii_uppercase`/`make_ascii_lowercase` change or compare ASCII letters only. `escape_default`, `escape_debug` and `escape_unicode` return an iterator that also prints itself and knows its length ([cases](../tests/conformance/library_slice4/char_methods.vva)). | Operate on Unicode scalars, never arbitrary code points. |
| Formatting | Arguments evaluate once in order; macros call source String/Formatter traits. Display, Debug ?/#?, [hexadecimal Debug x?/X?](../tests/conformance/pass/debug_hex.vva) on integer leaves, x/X/b/o, positional/named/captured arguments, escaped braces, width and precision written or taken from an argument (`{:w$}`, `{:.*}`), Unicode fill, alignment, sign/prefix/zero padding. Explicit zero width remains distinguishable. A literal precision `{:.N}` formats floats exactly and truncates text. Every Display value has `to_string()`. | write!/writeln! target String (Write in scope) or Formatter; arbitrary Write sinks remain unsupported. Errors stop later formatting; format! traps on failure. |
| Errors | `std::error::Error` is implemented as `impl Error for Fault {}` for a type with Display and Debug, and by the [errors of the library](../tests/conformance/library_slice5/error_trait.vva). | The trait has no `source`, and `dyn Error` is refused: a trait object cannot yet have supertraits. `&E` is no Error. |
| Debug | The declared std::fmt::Debug trait formats integers, f32, f64, bool, char, str/String, references, Box, slices/arrays/Vec, BTreeMap/BTreeSet, HashMap/HashSet, Option/Result, unit and tuples of one through twelve fields. Source DebugStruct/DebugTuple/DebugList/DebugMap/DebugSet builders preserve field order, child options, lazy alternate indentation and partial output on errors; all support finish_non_exhaustive. Map key/value sequencing is checked, and an error suppresses later child formatting. Collection Debug requires Debug bounds without Ord. derive(Debug) generates ordinary checked struct/enum implementations, including generic field obligations before use. | Unicode escaping follows the library's Unicode 17.0.0 table. A printable literal from `escape_debug` still displays after iteration consumes it. Builders retain the formatter's exclusive loan, not their entry arguments. No byte inspection, reflection intrinsic or opaque formatting authority is added. Iterator-based entries remain absent. |
| Option/Result | Canonical source declarations and re-exports; conditional derives, views, owned and/or/transpose and selected map/default combinators. Eager arguments evaluate before call, lazy callbacks only on selected variants; unused captures/payloads still clean up normally. | Some nested receiver expressions need annotations. Option::expect, Result::expect and Result::expect_err with a string-literal message trap at the call site with that message (Result omits its other payload); another message expression is evaluated and the trap keeps fixed library text. Result::unwrap and unwrap_err omit their dynamic payload and report the callee site; all sites retain their source path and line. To retain errno and the operation site, use an already granted output writer: `match operation() { Ok(value) => value, Err(errno) => { output.write(format!("operation: errno {errno}\n").as_bytes()); panic!("operation failed") } }`. |
| Option extras | xor, zip/unzip, flatten, replace/insert/get_or_insert/get_or_insert_default, take_if, is_some_and/is_none_or, ok_or/ok_or_else. None predicates yield false/true respectively. filter borrows the payload then keeps/drops the owner. take_if lends it exclusively, and a change stays when the predicate answers false. as_slice and as_mut_slice [view the payload](../tests/conformance/empty_view/option_slices.vva) as a slice of length one, and None as an empty one. | Returned views preserve selected input/factory origins. as_slice and as_mut_slice have the limits of `slice::from_ref` and `slice::from_mut`. |
| Option<&T>/Option<&mut T> | copied uses Copy without Clone; cloned invokes Clone once for Some, never None. | Owned clones may be independent, but nested views retain external origins. |
| Vec/slice access | is_empty/get/first/last and mutable slice counterparts; `iter_mut` on a Vec, slice or array; invalid get returns None, including usize::MAX. contains borrows query/elements and uses eq in order without copying/consuming. | Returned references retain collection footprints. |
| Collection copying/equality | extend_from_slice/to_vec clone in order; empty input does no clones. `vec![value; n]`, clone, to_vec, extend_from_slice and copy_from_slice handle [primitive scalar elements in bulk](../tests/conformance/bulk/scalars.vva); so does [fill](../tests/conformance/bulk/fill.vva) from 64 elements on. Vec Clone requires Clone; equality requires only PartialEq, checks length then element ==, and Vec ne negates the whole result. A Vec also compares with a slice or array, and a slice with an array, in the [pairs that Rust has](../tests/conformance/sequence_equality/pairs.vva). The two [element types may differ](../tests/conformance/sequence_equality/elements.vva) where they compare themselves: String or Cow<str> with each other, str or &str, references to such types, and sequences of them. So `Vec<String>` compares with `vec!["x"]`, but `Vec<Option<String>>` does not compare with `[Some("x")]`. A written `PartialEq<Other>` is not used. Nested types/floats/custom implementations follow selected traits. | Inherent clone/ne cannot replace generic contracts. Helper signatures and element constraints check independently. |
| `slice::from_ref`, `slice::from_mut` | View one value as a slice of length one, also when it is an array or Vec ([cases](../tests/conformance/value_slice/from_mut.vva)). No element is copied. The slice cannot outlive the value, and an exclusive one excludes every other access to it. | A reference stored in the value can be read through the exclusive slice but not replaced (E_BORROW). A value that is itself an exclusive reference or holds one refuses. from_mut refuses an owned type that a must-consume owner in the program can carry (E_OBLIGATION). |
| `&[]`, `&mut []` | An empty view covers no storage. It conflicts with no other view and [may leave its function](../tests/conformance/empty_view/returned.vva), for every element type. | An exclusive result needs a parameter that it could borrow from, so `fn f() -> &'static mut [T]` still refuses. A view of an empty Vec or an empty range of an array views that owner. |
| Slice/Vec helpers | starts_with borrows. copy_from_slice needs Copy and equal lengths, including array and Vec receivers. It and copy_within [never run a written Clone](../tests/conformance/bulk/copy_runs_no_clone.vva); repeat runs it for the first copy only. A nonempty fill moves its argument to the last slot. ends_with and join also accept Vec. get_mut takes the same ranges as get. [`fill_with`, `pop_if`, `repeat`, `sort_by_cached_key` and `concat`](../tests/conformance/library_slice4/slice_owners.vva) follow Rust; sort_by_cached_key calls its key once per element, in order, and not at all below two elements. [`extract_if`](../tests/conformance/library_slice4/slice_extract.vva) is lazy and linear, and leaves unvisited elements in place. `trim_ascii`, `trim_ascii_start`, `trim_ascii_end` and [`is_ascii`](../tests/conformance/library_slice4/bytes_ascii.vva) work on bytes. concat joins rows (Vec, array or slice) or text; join also puts one element or [a slice](../tests/conformance/method_forms/rows_by_borrow.vva) between Vec rows. Predicate split retains empty groups at delimiters. clear/truncate destroy removed elements forward. `Vec::remove` transfers the indexed element, shifts the tail in order and traps if the index is out of bounds. Stable sort/sort_by_key, retain and remove use ordinary checked source. sort_by_key requires only an ordered key, and keeps equal-key elements in their input order. | extract_if refuses elements that hold references. `into_boxed_slice` is absent, as `Box<[T]>` is. `select_nth_unstable`, `split_first_mut`, `split_last_mut` and `split_at_mut_checked` are absent: the checker refuses a call that returns two mutable views inside an Option, or the three views of select_nth_unstable. |
| Arrays | `map` and [`std::array::from_fn`](../tests/conformance/library_slice4/array_map.vva) build an array in index order and move owners; `Default` needs a Default element and stops at length 32, as in Rust ([refusal](../tests/conformance/std_values/reject_array_default.vva)). Slice methods (to_vec, windows, chunks, sort family, binary_search, first/last, split_first/split_last, strip_prefix/strip_suffix, rotate_left/rotate_right, get with any usize range) apply to arrays directly. | Built through a Vec, so `map` allocates. |
| Ordered maps/sets | BTreeMap uses an indexed AVL arena/free slots with logarithmic lookup/insertion/removal; BTreeSet reuses it, and has [`get` and `replace`](../tests/conformance/std_collections/set_replace.vva). Both have [`retain`](../tests/conformance/retain/collections.vva). Sorted shared/owned iteration [from both ends](../tests/conformance/library_slice4/ordered_ends.vva), with `len` except on `range`, map keys/values/first_key_value/last_key_value/pop_first/pop_last/retain, `entry` (or_insert, or_insert_with, or_insert_with_key, [insert_entry](../tests/conformance/library_slice4/ordered_entry_keyed.vva), or_default, and_modify, occupied and vacant entries), [first_entry, last_entry and remove_entry](../tests/conformance/library_slice4/ordered_end_entries.vva), get_key_value, [append, split_off, extract_if, into_keys and into_values](../tests/conformance/library_slice4/ordered_bulk.vva), indexing and lookup by any Borrow form of the key (indexing panics when it is absent), `range` over any RangeBounds, including a pair of Bounds (see range validation below), `range_mut` through its `for_each` and set first/last/pop_first/pop_last. Set `contains` and `remove` take any Borrow form of the value. [union, intersection, difference and symmetric_difference](../tests/conformance/library_slice3/ordered_set_operations.vva) are lazy, ascending views of both sets, which stay borrowed; is_subset, is_superset and is_disjoint compare whole sets. [collect and From](../tests/conformance/library_slice4/ordered_collect_drops.vva) read the whole source first, then drop all but the last of equal keys in key order. Clear/drop and partially consumed iterators destroy in key order; Clone/Default/equality ignore arena shape. | Entirely source algorithms over existing storage, not new trusted primitives. |
| Generational arenas | `std::arena::Arena<T, Kind>::new()` mints a nonzero execution-local incarnation; Copy value handles retain the nominal Kind, incarnation, slot and generation. get/get_mut lend temporary checked views, remove moves the value, and each lookup/removal validates all three runtime coordinates; removal increments the generation or retires an exhausted slot. | Distinct Kind is rejected statically. Inferred [brands](#branded-arena-handles) refuse proven foreign uses with E_BRAND. A runtime mismatch returns None or false. IDs and handles are execution-local. Generic field privacy is source-checked. [Million-node specimen](../examples/object_graph/README.md). |

[`BTreeSet::range`](../tests/conformance/library_slice4/set_range.vva) returns
`std::collections::btree_set::Range`. It borrows the stored keys and can run
from either end. Its bounds can use a [borrowed form of the key](../tests/conformance/library_slice4/set_range_text.vva).
On a nonempty map or set, range construction reads each bound once, start first.
An empty tree [skips both reads](../tests/conformance/library_slice4/set_range_bounds.vva)
and never checks for inverted or doubly excluded bounds.

For keys that compare equal, BTreeMap and BTreeSet [keep the last key](../tests/conformance/collection_ordering/equal_tree_keys.vva)
when built with array conversion or iterator collection. Insertion and extension
preserve the stored key. In both cases the map keeps the last value.

Map ranges [read each bound once](../tests/conformance/library_slice4/ordered_range_calls.vva).
A new or cleared map [skips the bounds](../tests/conformance/library_slice4/ordered_range_empty.vva).
After insertion the tree has a root even if removal later empties it.
An inverted range or [equal excluded bounds](../tests/conformance/library_slice4/ordered_range_excluded.vva)
then panic. These rules also apply to mutable ranges.

[Clone](../tests/conformance/collection_ordering/ordered_clone_order.vva) visits
entries in key order, cloning each key before its value. On owned map keys,
[`last`, `min` and `max`](../tests/conformance/collection_ordering/ordered_owned_ends.vva)
take the appropriate end directly. Ordered set difference and intersection
[track both remaining inputs](../tests/conformance/library_slice3/ordered_set_hints.vva)
when merging. If the sets meet only at an endpoint, intersection returns
[the left set’s value](../tests/conformance/library_slice3/ordered_set_endpoint.vva).

A map or set that is dropped whole drops its entries in key order. Rust drops them
node by node of its B-tree, which gives another order from 12 entries on.

### Heap and stable key ordering

`std::collections::BinaryHeap<T>` provides `new`, `len`, `is_empty`, `peek`,
`clear`, `iter`, `into_vec`, `Default` and conditional `Clone`. `for` walks a heap
and a shared borrow of one [in unspecified order](../tests/conformance/collection_ordering/heap_walk.vva). With `T: Ord`,
`push`, `pop` and `retain` maintain a max-heap, and `collect`, `from_iter`, `extend`
and `From` of a Vec or an array [fill one](../tests/conformance/collection_ordering/heap_collected.vva). Empty `peek`/`pop` return `None`;
`peek` borrows the actual owner. Equal elements have no stable pop order.
The [tie cases](../tests/conformance/collection_ordering/heap_ties.vva) record
the choices observed with Rust 1.101.0. Bulk construction builds the heap
from the bottom up. Pop moves the displaced tail to a leaf, choosing the
right child on ties, then sifts that tail up.
`into_vec` transfers every value in unspecified heap order. Ordinary owning
cleanup destroys the remaining values on normal scope exit or early return.

`Vec<T>::sort_by_key<K: Ord, F: FnMut(&T) -> K>` sorts ascending and preserves
input order within each equal-key class. T needs neither ordering nor copying.
The key must describe a consistent order; the number of calls is unspecified.
This Vec surface uses stable checked source merge sorting with O(n log n) key
calls and O(n) auxiliary storage. Heap push/pop use logarithmic comparison
paths, with existing amortized Vec growth for push. These are algorithmic
bounds, not a measured speed claim.

Both operations transfer existing affine owners without cloning payloads.
[Collection qualification](../tests/collection-ordering/README.md) defines the
permutation, ordering, stability and normal-exit drop laws and their independent
mutants. They are tested laws, not additional facts trusted by the IR checker.
Slice/array key sorting and custom ordering traits remain separate work.

### Copy on write and double-ended collections

`std::borrow::Cow<'a, B: ?Sized + ToOwned>` is an ordinary enum containing
`Borrowed(&'a B)` or `Owned(B::Owned)`. `ToOwned::Owned: Borrow<Self>`
connects the representations: sized `Clone` values own their own type, `str`
owns `String`, and a cloneable slice owns `Vec<T>`. The sized blanket
implementation of `clone_into` uses `Clone::clone_from`. For a slice,
[`clone_into`](../tests/conformance/conversion_traits/slice_clone_into.vva)
drops excess target elements first, updates the common prefix with
`clone_from_slice` and appends clones of the remaining elements.

`to_mut` materializes a borrowed value once, then returns a mutable view of the
owned payload. An already owned payload is reused. `into_owned` materializes
a borrowed value and moves an owned value. Cloning a borrowed Cow preserves the
view; cloning an owned Cow uses the referent's `ToOwned` implementation.
Ordinary enum cleanup drops each owned payload exactly once. `Borrow`, `AsRef`,
`PartialEq`, `Eq`, `PartialOrd`, `Ord` and `Hash` delegate to the declared referent.
[`Debug`](../tests/conformance/library_impls/cow_debug.vva) and
[`Display`](../tests/conformance/library_impls/cow_display.vva) format the active
payload. Each requires the trait on both `B` and `B::Owned`.
Owned payloads that contain views retain those external origins.
For slices, the [first `to_mut`](../tests/conformance/std_cow/materialize_rows.vva)
on a borrowed value clones the elements in order. An [owned vector](../tests/conformance/std_cow/reuse_rows.vva)
is reused without cloning. References inside [cloned](../tests/conformance/std_cow/reject_clone_log_escape.vva)
or [moved](../tests/conformance/std_cow/reject_owned_log_escape.vva) elements still borrow
their targets. For example, copying a slice of string views
[keeps the strings borrowed](../tests/conformance/std_cow/reject_nested_write.vva).
A `Cow<str>` also compares with str, `&str` and String by `==`
([case](../tests/conformance/std_cow/text_equality.vva)).
`AsRef<str>` and `AsRef<[u8]>` cover String and str, `AsRef<[T]>` covers Vec, slices
and arrays, and references forward to what they view, so `fn f<S: AsRef<str>>(s: S)`
takes a String, `&String` or text ([case](../tests/conformance/text_conversions/as_ref.vva)).
`owned.as_ref()` on a String itself is refused as ambiguous: call `as_str()` or `as_bytes()`.

`std::ops::Deref` declares `type Target: ?Sized`. Unary `*` on a source
implementer calls the ordinary checked `deref` helper, while references and
Box keep their existing behavior. `&*cow` and explicit `deref()` borrow the
referent. Mutating through this shared view refuses; use `to_mut` first.
A shared reference to an implementer also coerces where a reference to its
target is declared: `&cow` serves as `&str`, through as many `deref` calls as
the targets need. An exclusive reference does the same through `deref_mut`:
`&mut w` serves as `&mut Target` for an argument, a typed local and a result.
A generic definition decides how many steps lead to the declared type, and every instance
[takes as many](../tests/conformance/deref_coercion/generic_steps.vva), also where it
is its own target. A later use never decides what a named value was made as: after
`let x = id(&w); read(x)` the value is still `&W`, and [each use](../tests/conformance/deref_coercion/later_use.vva)
makes [its own calls](../tests/conformance/deref_coercion/later_calls.vva). The same holds for
[each part](../tests/conformance/deref_coercion/named_parts.vva) of a named value: after `let x = Some(&text)`
an `Option<&str>` [is refused](../tests/conformance/deref_coercion/reject_named_holder.vva). [Coercion cases](../tests/conformance/deref_coercion/).
The operand of a constructor coerces to what the context asks for: `Some(&text)` is an
`Option<&str>` [where one is declared](../tests/conformance/deref_coercion/constructor_context.vva), and a field
of a tuple likewise. It converts [as any reference does](../tests/conformance/deref_coercion/constructor_targets.vva):
through a type's own `Deref`, exclusively through `DerefMut`, or to a trait object.
Vec, Box, String, Cow and
[references](../tests/conformance/trait_paths/reference_deref_bound.vva) implement `Deref`. `DerefMut` adds `deref_mut`, implemented for
Vec and Box; String has no exclusive form because `&mut str` has no representation.
A dot call [follows the chain](../tests/conformance/deref_methods), so a `Cow<str>` has the
[`str` methods](../tests/conformance/std_cow/text_methods.vva) and a `Cow<[T]>` those of a slice.
A place behind unary `*` that is written or borrowed exclusively, as in `*w += 2` and
`(*w).n = 5`, [calls `deref_mut`](../tests/conformance/deref_methods/written.vva) after the
incoming value is evaluated.

`Cow::from(&value)` uses the inherent borrowed constructor. Ordinary
`From<String>` and `From<Vec<T>>` implementations support owned
`Cow::from(value)`, qualified `From::from` and owned `into()`.
The library still provides no general `From<&B>` implementation for `Cow`.
Its `B: ToOwned` prerequisite lies outside the supported constructor rule.
The inherent constructor retains the input loan. Cow values that contain
shared views obey the ordinary container loan rules.

`std::vec::IntoIter` reexports the existing owning iterator. `std::iter::Rev`
and `DoubleEndedIterator::next_back` reverse owning and shared slice iteration
and [bounded integer ranges](../tests/conformance/pass/core_range_iteration.vva).
Both ends of a range share one remaining interval. An inclusive singleton yields
once from either end, even at the integer minimum or maximum.
`enumerate().rev()` on slices retains original indices and element origins.
The [default `ExactSizeIterator::len`](../tests/conformance/library_slice4/exact_default_len.vva)
calls `Iterator::size_hint` once and returns the lower bound. It
[traps](../tests/conformance/library_slice4/exact_default_mismatch.vva) if
the upper bound is absent or differs from the lower bound. An implementation
can supply its own `len`. Owning iteration uses
front/back cursors over ordinary optional slots; partially consumed iterators
drop the remaining payloads in forward order.

A [consuming fold](../tests/conformance/library_slice4/fold_nested_captures.vva)
drops its callbacks in capture order before dropping their source. For
`map`, the consumer drops before the mapping function. For `filter`,
[`filter_map`](../tests/conformance/library_slice4/fold_filter_map_capture.vva)
and [`inspect`](../tests/conformance/library_slice4/fold_take_inspect.vva)
the adapter callback drops first. A fold through `by_ref` leaves the
adapter in place. Its [result](../tests/conformance/library_slice4/fold_view_capture.vva)
can still borrow from the items.

[`chain`](../tests/conformance/library_slice4/fold_source_capture.vva)
finishes its first source before folding the second.
[Skipping a prefix](../tests/conformance/library_slice4/fold_prefix_capture.vva)
borrows the source until the rest can pass to the fold. A
[reverse fold with a cached front](../tests/conformance/library_slice4/fold_peeked_capture.vva)
finishes the source before passing that front to the consumer.
[`flat_map`](../tests/conformance/library_slice4/fold_flat_map_capture.vva)
lends the consumer to successive rows. When each row can yield at most
one item, the outer fold owns the consumer.
[`filter(...).count()`](../tests/conformance/library_slice4/filter_count_hint.vva)
asks for the source's size hint once before testing any items.

[`std::iter::FusedIterator`](../tests/conformance/trait_resolution/fused_iterator.vva)
is an ordinary marker trait extending `Iterator`. It promises that after `next`
returns `None`, later calls return `None` too. The library implements it for
Vec and array iterators, slice iterators, integer ranges, Option and Result
iterators, [text iterators, empty, once_with and repeat_with](../tests/conformance/trait_resolution/fused_text_sources.vva),
and adapters that preserve exhaustion. It also covers the iterators of
[ordered and hash maps](../tests/conformance/trait_resolution/fused_maps.vva),
[sets and their set operations](../tests/conformance/trait_resolution/fused_sets.vva),
[`VecDeque` and `LinkedList`](../tests/conformance/trait_resolution/fused_deque_list.vva).
For a fused source, `fuse()` keeps the iterator after exhaustion, including
[the predicate captured by `extract_if`](../tests/conformance/trait_resolution/fused_extract_drop.vva).
[`from_fn`](../tests/conformance/trait_resolution/reject_fused_from_fn.vva)
can resume after returning `None`. The `map` adapter requires
a [fused source](../tests/conformance/trait_resolution/reject_unfused_iterator.vva).
`fuse()` remembers exhaustion even if the source can resume.

`std::collections::LinkedList` offers Rust's stable list operations over
[two vectors](../library/linked_list.vva), the front one reversed. Push and pop at either end are amortized
constant time, but unlike Rust a single one can take linear time, `append` costs
the length of the appended list, and `split_off` and `iter_mut` cost the length
of the list. Clone, `==`, Hash, Debug, Default, `extend`, `collect`, conversion
from an array and iteration by value, by reference and by mutable reference work
as in Rust, and so do the comparisons; elements drop from front to back. `extend`
takes values, not references, and `extract_if` is missing.

`std::collections::VecDeque` is an ordinary ring over `Vec<Option<T>>` with
front/back push and pop, checked access, reserve/capacity, clear, truncate,
append, [`insert` and `remove`](../tests/conformance/library_slice4/deque_edit.vva)
at any position (moving the shorter side; `insert` panics past the length and
`remove` returns None), `retain`/`retain_mut` (refused elements drop after the last call), `rotate_left`/`rotate_right` (panicking past the length), `Index<usize>`, `IndexMut<usize>`,
shared, [exclusive](../tests/conformance/deque_items/iter_mut.vva) and owning iteration,
[`extend` and `collect`](../tests/conformance/deque_items/extend_collect.vva), Clone, Default and
conversion from Vec, also as `VecDeque::from(vec)`. `iter_mut` first moves a ring that
passes the end of its storage to the start, because an iterator holds one exclusive
slice. The cells are optional, so there is no `make_contiguous` or `as_slices`.
Growth and wraparound preserve logical order.
[`drain(range)`](../tests/conformance/deque_items/drain.vva) checks the bounds,
moves the selected elements into a second deque in
[logical order](../tests/conformance/deque_items/drain_ring.vva) and returns a
double-ended iterator with an exact length. The original deque keeps its capacity
and [stays lent](../tests/conformance/deque_items/reject_drain_unused.vva)
until the iterator ends. Dropping the iterator
[destroys the unconsumed elements](../tests/conformance/deque_items/drain_drop.vva)
from the front. Truncate and cleanup destroy
removed elements in [forward logical order](../tests/conformance/std_collections/deque_edit_drop.vva).

[`clone_from`](../tests/conformance/deque_items/clone_from.vva) drops the old
elements before cloning the source from front to back and
[reuses the ring](../tests/conformance/deque_items/clone_from_reuse.vva) when it fits.
Like default `clone_from`, it requires a target without stored views.
Capacity counts ring slots. It can differ from Rust's for small or zero-sized
elements and after conversion from a Vec, whose spare capacity is a hint here.

A recursive record in a deque can carry a shared view through
[growth across the end of the buffer](../tests/conformance/container_views/recursive_deque_grow.vva)
and [insertion or removal on either side](../tests/conformance/container_views/recursive_deque_edit.vva).
The view can outlive the deque if its source stays alive. The source must
outlive each use of the view, whether the record
[stays in the deque](../tests/conformance/container_views/reject_recursive_deque_grow.vva)
or [leaves it](../tests/conformance/container_views/reject_recursive_deque_remove.vva).
The usual heap-element and view restrictions apply.

The intrinsic types `Vec` and `Box` can be
[imported through std](../tests/conformance/prelude_names/hosted_containers.vva)
or alloc, including through a renamed crate or module.

### Regular expressions

`std::regex` has the syntax and results of Rust's `regex` crate 1.x: the leftmost
match, with alternatives in written order. `Regex` works on `str` and
`std::regex::bytes::Regex` on `[u8]`.

| Part | Behavior | Limit or difference |
| --- | --- | --- |
| Compile | `Regex::new(pattern)` and `RegexBuilder` with `case_insensitive`, `multi_line`, `dot_matches_new_line`, `swap_greed`, `ignore_whitespace` and `unicode`. `Error` gives `reason()` and the byte `position()` in the pattern. | At most 65,536 steps, 100 levels and 100 named groups. |
| Search | `is_match`, `find`, `find_iter`, `captures`, `captures_iter`, and `_at` forms that start later but still see the text before. | `find_iter` over patterns such as `a[^z]*z\|a` is quadratic, as in Rust. |
| Groups | `Captures::get(1)`, `name("year")`, `expand`; `capture_names` and `captures_len` on the pattern. | No indexing by `caps[1]`. A group inside `x{0}` still counts; Rust omits it when no later group follows. |
| Replace, split | `replace`, `replace_all`, `replacen` with `$1`, `${name}` and `$$`; `replacen_literal`; `replace_all_with` for a closure; `split`, `splitn`. | A closure has its own method, since one trait cannot cover both text and closures here. |
| Refused | Backreferences, lookaround and atomic groups, each with its reason; CRLF mode `(?R)`; `(?-u)` parts that match invalid UTF-8 in a `str` pattern. | A group in place of lookaround covers many uses. |
| Unicode | 17.0.0: general categories, scripts, `Alphabetic`, `Lowercase`, `Uppercase`, `White_Space`, `Any`, `Assigned`, `ASCII`; `\w`, `\d`, `\s`, `\b` and simple case folding. | No script extensions, blocks, ages or segmentation properties. |

A pattern in the program can be checked by the compiler. A wrong one is `E_CONST_EVAL`
at the constant, with the reason. The number of groups becomes part of the type, so
taking a match apart into the wrong number of groups is `E_TYPE`:

```rust
use std::regex;
let date = regex!(b"([0-9]{4})-([0-9]{2})").compile();
if let Some([_, year, month]) = date.groups("2026-12") { /* year, month: Option<Match> */ }
```

`std::bytes_regex!` does the same for `[u8]`. Both macros stand at the root of `std` and are
never in scope without a path or an import. `use std::regex;` binds the module and the macro.

One search takes time proportional to the pattern's steps times the text for every
pattern. A `Regex` fills up to 2 MiB with automaton states for each direction, plus one
state, and up to 4.5 MiB for text outside ASCII; vectors can reserve twice that. It holds a `RefCell`, so give each
worker its own. The module is loaded only for programs that spell `regex`. Tables come
from [the generator](../tools/regex-unicode.py).
Programs that use the library's Unicode tables carry Unicode data, so whoever distributes
them must include the Unicode License V3 text from [NOTICE](../NOTICE).
[Cases](../tests/conformance/library_regex/).

### Values placed before they are known

`std::antivalue` writes a length or checksum before it exists. `Draft::later` gives
a `Later<T>`, which marks places in the output, and a `Hole<T>`, which must be
filled exactly once:

```rust
use std::antivalue::{Be, Draft};
let mut packet = Draft::new();
let (len, hole) = packet.later::<Be<u32>>();
packet.place(len);
let start = packet.len();
packet.write(body);
let size = (packet.len() - start) as u32;
hole.fill(&mut packet, Be(size));
let bytes = packet.finish().unwrap();
```

| Part | Behavior |
| --- | --- |
| Values | `Be<T>` and `Le<T>` for u8 to u128. Implement `Field` (`width` and `encode`) for another fixed-width encoding. |
| `Later<T>` | Copy: store it, pass it on, or place it several times. It holds no number, so using it as one is `E_TYPE`. |
| `Hole<T>` | Linear. A normal return without filling it is `E_OBLIGATION`, a second fill is `E_MOVE`, another draft is `E_BRAND`. |
| `give_up` | Ends a hole without a value, for an error path. `finish` then returns None. |
| `finish` | All bytes not yet taken, or None while a hole is open. |
| `take_settled` | The bytes before the first open place, for any file, socket or other writer. The draft keeps the rest, so a length at the front keeps everything behind it in memory. |

Holes can wait in a `Vec` if a `while let Some(hole) = holes.pop()` loop empties it;
a vector that may still hold one is `E_OBLIGATION`. An `Option`, tuple or sealed struct
can hold one too; an ordinary struct, a `Box` or a closure cannot. Each turn of a loop can make its
own pair. Where [brands](#branded-arena-handles) lose track, such as holes of two
drafts in one `Vec`, filling through the wrong draft panics while running. Placing a
`Later` after its hole was filled also panics.

A trap ends the program with its holes unfilled, as for every
[linear value](#linear-values-and-normal-return-obligations). Bytes from `take_settled`
may have left by then; they never include an open place.

The module is loaded only for programs that spell `antivalue`.
[Example](../examples/antivalue.vva) · [Cases](../tests/conformance/library_antivalue/).

### Checked interior mutation

`std::cell::Cell<T>` and `std::cell::RefCell<T>` (also under `core::cell`) are
sealed library values with independently checked storage. Through a shared
reference, `Cell` offers `get` (Copy payloads), `set`, `replace`, `take`
(Default payloads) and `update`. `into_inner` consumes the owned cell. It never
lends its payload, so each primitive transition copies or exchanges it whole. `RefCell` offers `borrow`,
`borrow_mut`, `try_borrow`, `try_borrow_mut`, `replace`, `replace_with`,
`take` and `into_inner`. Both implement Clone, Default, PartialEq, Eq and
Debug under Rust's bounds, with `RefCell { value: <borrowed> }` while an
exclusive borrow is live.

`Ref<'b, T>` and `RefMut<'b, T>` are affine guards. They dereference to the
payload wherever a reference or Box would: `*guard`, field and index
selection, method calls and formatting; a `RefMut` in a mutable binding or
behind `&mut` also assigns. Where `&T` or `&mut T` is expected, `&guard`
or `&mut guard` lends the payload
([cases](../tests/conformance/cells/guard_argument.vva)).
A guard releases its borrow when it is destroyed,
at the same point Rust destroys it: the end of its binding's scope, the end of
the statement that created a temporary guard, or `drop(guard)`. The
[scope of a temporary](#temporary-scopes) decides which guards a match, an `if let`
or a condition still holds. Guards
move into and out of functions and view aggregates under ordinary per-leaf
origin contracts. Explicit guard lifetime annotations and declared outlives
relations preserve those contracts; an unrelated longer lifetime is rejected.
A returned payload view must borrow the guard itself, including when the guard
arrived as a function argument.

Multiple shared borrows may overlap. A conflicting `borrow` or
`borrow_mut` traps where Rust panics; there is no unwinding, so no destructor
runs afterwards. `try_borrow` and `try_borrow_mut` return `BorrowError` or
`BorrowMutError` instead. A view of the payload cannot outlive its guard, and a
cell cannot move or be destroyed while a guard exists: both refuse with
`E_BORROW`, as Rust refuses them.

Neither cell type is Sync. A cell is Send when its payload is Send; guards
are neither Send nor Sync. A shared reference to a cell therefore cannot
satisfy a Send requirement.

| Form | Meaning | Rejection or rewrite |
| --- | --- | --- |
| Shared mutation | A shared reference no longer implies that the bytes inside a cell are unchanged across a call or a cell operation. Bytes outside cells keep that guarantee. | None. |
| Payloads | Any sized owned value, including Vec, String, Box and nominal types with destructors. Each owned payload is moved out or destroyed once, including custom cleanup during replacement and cell destruction. | A cell cannot store a view, including `Cell<&T>` and a guard: `E_BORROW`. Store an owned value or an owner index. |
| Guards in storage | Locals, parameters, results and view aggregates. | Guards are views, so `Vec<Ref<T>>` and `Box<RefMut<T>>` refuse with `E_BORROW`. Keep each guard in a local. |
| Tail expressions | A temporary guard in a block's tail expression is released before the block's locals, so `cell.borrow().len()` may end a function that owns `cell`. | None. Rust before the 2024 edition refuses that form (E0597). |
| Other cell forms | None. | `swap` exchanges two RefCells, or two Cells of a Copy type ([case](../tests/conformance/cells/swapped.vva)). `Cell::swap` without Copy, `get_mut`, `Cell::from_mut`, `Ref::map`, `Ref::clone` and `Ref::leak` are not implemented. `UnsafeCell`, `OnceCell`, `LazyCell` and interior-mutable statics keep `E_CAPABILITY` or the static refusal. Unsized payloads refuse. |

Cases: [cells](../tests/conformance/cells/cell_values.vva),
[aliasing writes](../tests/conformance/cells/cell_shared_alias.vva),
[guards as values](../tests/conformance/cells/refcell_guard_contracts.vva),
[named guard regions](../tests/conformance/cells/refcell_annotated_guard.vva),
[payload destruction](../tests/conformance/cells/cell_payload_drop.vva),
[temporaries](../tests/conformance/cells/temporaries.vva),
[conflict trap](../tests/conformance/cells/refcell_conflict_writer.vva). The
[representation](ir.md#interior-mutation) is part of the checked IR.

### Shared ownership

`std::rc::Rc<T>` shares one value between owners in one thread. `Rc::new` makes
the first handle, `clone` or `Rc::clone(&handle)` another, and
`Rc::strong_count(&handle)` counts them. The last handle that ends destroys the
value. `*handle`, field and index selection, method calls and formatting reach
the value; `&Rc<T>` converts to `&T`. `handle.clone()` clones the handle, and
`(*handle).clone()` the value. Rc implements Deref, AsRef, From, Default,
PartialEq, Eq, PartialOrd, Ord, Hash, Debug and Display under Rust's bounds,
and is neither Send nor Sync. Ordering compares the payloads. When `T: Eq`,
[two handles to one block](../tests/conformance/library_payloads/rc_alias.vva)
compare equal without reading the payload, even during an exclusive `RefCell` borrow.
For `T: PartialEq` alone the comparison still runs, so an Rc holding NaN compares unequal to itself.

`Rc::downgrade(&handle)` makes a `Weak<T>`, which does not keep the value.
`weak.upgrade()` returns `Some(handle)` while an Rc is left and `None` as soon as
the last one ends, also inside the value's own destructor. Use it for the link that
would close a cycle: from a child to its parent, from a list node to the one before
it, or from a subject to its observers. `Weak::new()` and `Default` make one without
a value, `weak.ptr_eq(&other)` compares blocks, and `strong_count`, `weak_count` and
`Rc::weak_count(&handle)` count as in Rust. The memory of the block, not the value,
stays until the last Weak ends.

The value can be changed or taken while one handle is left. `Rc::get_mut(&mut handle)`
returns `Some(&mut value)` if no other Rc or Weak shares it and `None` otherwise.
`Rc::make_mut(&mut handle)` clones a value that another Rc shares into a block of its
own first. If only Weak handles share it, the value moves without a clone and they no
longer upgrade. `Rc::try_unwrap(handle)`
returns the value or gives the handle back, `Rc::into_inner(handle)` returns an
Option and `Rc::unwrap_or_clone(handle)` clones a shared value.
`Rc::ptr_eq(&a, &b)` tells whether two handles share one block. These are functions
and not methods, so the value's own methods keep their names.

`get_mut` and `make_mut` refuse a value that holds a type with a
[sealed invariant](ir.md#mutable-sealed-invariants) with `E_SEAL`, because their
result would carry the owner out of the function that checks it. The same holds for
any function that returns such a view. The other functions accept these values.

An `Rc<T>` converts to `Rc<dyn Trait>` where that type is expected, and a `Weak<T>`
to `Weak<dyn Trait>`. The block and its counts stay the same. Methods, calls of an
`Rc<dyn Fn(A) -> R>`, `clone`, `downgrade`, `upgrade`, `ptr_eq`, the counts and
`get_mut` work on both. `let weak: Weak<dyn Trait> = Rc::downgrade(&handle);` converts
the result of the call; Rust needs a separate binding for that. A shared value
holds no view, so an erased handle needs no `'static` bound: `fn f<T: Trait>(r: Rc<T>)
-> Rc<dyn Trait>` and a function that returns `Rc::get_mut(handle)` as `&mut dyn Trait`
are accepted, where Rust asks for `T: 'static` and `dyn Trait + 'static`.

To change a value that stays shared, put a `Cell` or `RefCell` in it:

```rust
use std::cell::RefCell;
use std::rc::Rc;
fn main() -> usize {
    let log = Rc::new(RefCell::new(Vec::new()));
    let writer = log.clone();
    writer.borrow_mut().push(7);
    let length = log.borrow().len();
    length
}
```

| Form | Meaning | Rejection or rewrite |
| --- | --- | --- |
| Views of the value | A view borrows the handle it was read through, also when another handle would keep the value alive. | Ending, moving or replacing that handle refuses with `E_BORROW`, as in Rust. |
| Payloads | Any sized owned value without views, capabilities or linear values, and `dyn Trait` with empty owning cleanup. | `Rc<&T>`, which Rust accepts, refuses with `E_BORROW`. Store an owned value or an owner index. `Rc<str>` and `Rc<[T]>` refuse: use `Rc<String>` or `Rc<Vec<T>>`. |
| Cycles | A cell can close a cycle. It is freed if one link is a `Weak` and never freed otherwise, as in Rust. | None. |
| `par` | An arm may make and end its own handles. | A handle in an input or a result, at any depth, refuses. |
| Other forms | None. | `Rc::new_cyclic` is not implemented: build the value with `Weak::new()` in a `RefCell` and store the downgraded handle afterwards. |

[Cases](../tests/conformance/rc/). The [representation](ir.md#shared-owners) is part of
the checked IR.

### Deterministic hashing and hash collections

`std::hash` provides ordinary source `Hash`, `Hasher` and `BuildHasher`
contracts, `DefaultHasher`, `RandomState` and `BuildHasherDefault<H>`.
The default hasher is 64-bit FNV-1a followed by a fixed fmix64 avalanche,
which mixes high input bits into the low bucket bits. Integer helpers write
little-endian bytes; `RandomState` always constructs the same default state and
reads no entropy. The fixed `DefaultHasher` algorithm and deterministic
`RandomState` are valvalia extensions; Rust does not specify these guarantees.
FNV-1a is neither a cryptographic hash nor protection against deliberately
colliding keys.
Custom builders use `with_hasher` or `with_capacity_and_hasher`.

`Hash` covers the twelve integer types, bool, char, unit, tuples through twelve
fields, str/String, slices/arrays/Vec, Option, references and Box. References
hash their referents. String and Vec delegate to their borrowed representations;
strings terminate their byte sequence, sequences include their length, and
Option includes its variant.
[Integer slices](../tests/conformance/conversion_traits/hash_integer_slices.vva)
write the length with `write_usize`, then submit the element bytes in one
`write` call even for an empty slice. The `u8` case passes the slice directly.
Other integer types use a temporary byte vector. The default `write_usize`
passes little-endian bytes directly to `write`. [IPv4 and IPv6
addresses](../tests/conformance/conversion_traits/hash_addresses.vva) use
`write_u32` and `write_u128` respectively, with the octets in network order
in the byte stream. Equal keys must hash equally. Custom `Borrow<Q>`
implementations must preserve the key's equality and hashing meaning.

[Tuples of any arity](../tests/conformance/tuple_comparison/) implement each
of `PartialEq`, `Eq`, `PartialOrd` and `Ord` when all fields implement that trait.
Ordering compares fields from left to right. `Default` covers tuples through
twelve fields and arrays through 32 elements. Empty arrays need no element
bound. Copies have no arity or length limit
([cases](../tests/conformance/std_values/trait_limits.vva)).
`#[derive(Hash)]` supports named, tuple and unit structs and enums through an
ordinary generated implementation of the canonical `std::hash::Hash` trait.
The method's `Hasher` bound must also resolve to the canonical library declaration.
Reexports of either standard trait retain that identity; a distinct shadowing
trait rejects, including one with a blanket implementation for standard hashers.
The generated `hash<H: Hasher>(&self, state: &mut H)` calls the exact field
trait implementation in declaration order, with shared field borrows and an
explicit reborrow of the mutable state. Inherent methods named `hash` cannot
replace those calls. Unit/empty structs hash no fields. Nested derived values,
references, tuples, Option, Vec and String use their ordinary Hash contracts.

Enums with multiple variants first write the selected discriminant, then hash
that variant's fields in declaration order. The discriminant uses `isize` by
default or the integer type named by `repr`, through the corresponding Hasher
method. Derived enum discriminants retain the ten representations through
64 bits, including usize/isize. `#[repr(i128)]` and `#[repr(u128)]` with derived
Hash remain explicitly refused, even though wide fields and ordinary wide Hash
implementations are supported. This hashing rule does not add a
representation/layout ABI promise. Explicit
constant paths and arithmetic retain their authored expressions; following
implicit variants add their offset in the representation, including a valid
signed run across its full range. Single-variant enums hash only their fields,
and a unit singleton writes nothing. Empty enums have an ordinary empty Hash
body; no safe value can invoke it. Struct field sequences and enum tag/field
sequences match equivalent hand-written implementations.

Each declared type parameter gains a Hash bound in the generated implementation;
lifetime and const parameters are not trait-bounded. Declaration defaults are
removed from implementation binders, and existing bounds/where predicates are
preserved. Ordinary generic definition checking rejects a non-Hash field even
without a call, and using a generic derived type with a non-Hash argument rejects.
Duplicate derives and overlapping manual implementations reject. Const parameters
on nominal declarations and execution of local nominal declarations retain their
existing separate refusals.

The parser's generated graph has an independent complete origin validator:
canonical Hash/Hasher and nominal identities, generic contracts, exact field
sequence, enum arms/tags, state reborrows, lexical containers and unique generated
node ownership must agree with the defining declaration. Both standard traits are
authenticated through their library declaration identities. The nominal target
is anchored to the parsed declaration's module and structural item container;
resolved node scopes and generated block parents must retain that owner, including
when every generated context is changed together. Queries identify these methods
as `derive-hash`, and direct source edits of their unwritten bodies refuse.
No new checked-IR operation, trusted checker rule, runtime hashing operation or
heap-view permission is introduced.

`std::collections::{HashMap<K, V, S = RandomState>, HashSet<T, S = RandomState>}`
own entries in checked source storage. Buckets contain indices, and ordinary
loans govern returned views. Borrowed keys and values keep their referents
live through the map's storage. Construction, length and iteration need no key
comparison bounds; key operations require `Eq + Hash` and a `BuildHasher`.
`Default` constructs the chosen builder through `S::default()`.

| Surface | Operations and behavior |
| --- | --- |
| Construction and capacity | `new`, `with_capacity`, custom-builder constructors, `default`, `len`, `is_empty`, `capacity`, `reserve`, [`try_reserve`, `shrink_to`, `shrink_to_fit`](../tests/conformance/std_hashmap/capacity_control.vva), `hasher`, `clear`. `try_reserve` returns an error for a size that no address space holds; an allocation the host refuses still traps R0006. Capacity and reservation describe the bucket load threshold; entry storage grows separately. |
| Map lookup and mutation | `insert`, `get`, `get_mut`, `get_key_value`, `contains_key`, `remove`, `remove_entry`, `retain`, [`extract_if`](../tests/conformance/std_hashmap/extract_if.vva). Insertion returns the replaced value and preserves an equal stored key. |
| Borrowed lookup | `K: Borrow<Q>` with `Q: ?Sized + Hash + Eq` permits str lookup in a String-keyed map and slice lookup in a map keyed by [Vec or by an array](../tests/conformance/map_index_keys/array_by_slice.vva). |
| Entry | `entry`, `key`, `or_insert`, `or_insert_with`, `or_insert_with_key`, `insert_entry`, `or_default`, `and_modify`, and occupied/vacant access, insertion and removal. Vacant insertion moves the key once; lazy defaults run only for a vacant entry. `insert_entry` drops a replaced value and returns the [occupied entry](../tests/conformance/std_hashmap/entry_keyed.vva). |
| Shared and owned iteration | Map `iter`, `keys`, `values`, owned `into_iter`, `into_keys` and `into_values`, shared `IntoIterator`, and `drain`; sets provide corresponding key iterators. Shared, owned and drain iterators expose their remaining length through `ExactSizeIterator`. Dropping a drain or owning iterator drops its remaining entries. |
| Collection traits | `FromIterator`, `Extend`, `Clone`, `PartialEq`, `Eq`, and `Debug`. Equality compares membership and values independently of insertion order. Both types accept `collect` and `from_iter`. |
| Set operations | `insert`, [`replace`](../tests/conformance/std_collections/set_replace.vva), `contains`, `get`, `remove`, `take`, `retain`, `union`, `intersection`, `difference`, `symmetric_difference`, `is_disjoint`, `is_subset`, and `is_superset`. |

A HashMap drain holds the map until the drain drops,
[even if unused](../tests/conformance/library_impls/reject_drain_unseen.vva).
An [unused `extract_if` iterator](../tests/conformance/library_impls/extract_unseen.vva)
can release the map earlier. A [later use](../tests/conformance/library_impls/reject_extract_held.vva)
keeps the borrow active. Each extraction removes its entry before yielding.
Dropping the iterator early [keeps the remaining entries](../tests/conformance/library_impls/extract_cleanup.vva).

Iteration follows insertion order, including after growth and compaction.
This insertion order is a valvalia extension; Rust leaves hash iteration
order unspecified.
Replacing a value leaves its position unchanged; removing and reinserting a
key places it last. Set difference follows the left set, and intersection the smaller one (the left
one when both have the same length).
[Union](../tests/conformance/std_hashmap/union_representatives.vva) visits the
larger set first, then the values unique to the smaller set. Equal lengths
favor the left set. Symmetric difference visits left-only elements, then
right-only elements. Debug follows insertion order. A custom hash builder
[clones and drops](../tests/conformance/std_hashmap/builder_order.vva) before the entries.

Bucket chains give constant lookup work when collision chains remain bounded;
the worst case is linear in the number of entries. Insertion and removal
include amortized growth and compaction costs. Stable compaction bounds the
retained entry slots by the live population, so a complete iteration is linear
in that population, independently of reserved bucket capacity. Growth initializes
the new bucket array; clear and drain setup also visit the retained bucket array.

Both maps provide `values_mut` as an ordinary `Iterator` with adapters and
`len`. BTreeMap also supports [iteration from the back](../tests/conformance/map_loops/values_iterator.vva).
Direct `for` loops over `values_mut` lend one value per iteration.

BTreeMap's `iter_mut` implements `Iterator`, `DoubleEndedIterator`,
`ExactSizeIterator` and `FusedIterator`. Its [entries](../tests/conformance/map_loops/ordered_entries_ends.vva)
may coexist after dropping the cursor. A [copy of a key reference](../tests/conformance/map_loops/reject_ordered_entry_alias.vva)
keeps the map borrowed. Both `iter_mut` and `values_mut` visit entries in key
order, rebuilding the tree when the slots are out of order. Reversing either
iterator gives `std::iter::Rev`. Bounded `range_mut` lends one entry per
round and keeps its type when reversed ([cases](../tests/conformance/map_loops/reversed.vva)).

The map may be in a variable, a field, an element, a box, or behind a RefCell guard
([cases](../tests/conformance/map_loops/holders.vva)). As over `&mut` Vec,
`for .. in map` moves a variable `map: &mut HashMap`; `&mut *map` keeps it.
An entry loop also accepts a cursor [returned from a function](../tests/conformance/map_loops/bound_iterator.vva)
or [a map borrowed through a call](../tests/conformance/map_loops/map_from_call.vva) when the key
and value occupy separate fields below an exclusive reference.
A loop may [read a borrowed key](../tests/conformance/map_loops/reference_key.vva)
while using the corresponding value. Reordering [borrowed keys](../tests/conformance/map_loops/ordered_borrowed_keys.vva)
keeps their [owners borrowed](../tests/conformance/map_loops/reject_ordered_key_owner.vva).

A loop converts its operand itself, so `for .. in IntoIterator::into_iter(&mut map)` is
the same loop ([case](../tests/conformance/map_loops/converted.vva)).
The full path `<&mut BTreeMap<u16, u8> as IntoIterator>::into_iter(&mut map)` is too, and
states the type of the operand ([case](../tests/conformance/map_loops/qualified.vva)).
A generic function with an `IntoIterator` bound accepts
[`&mut BTreeMap`](../tests/conformance/map_loops/ordered_entries_adapters.vva).
It also accepts [`&mut HashMap`](../tests/conformance/std_hashmap/separate_entries.vva).
HashMap's `iter_mut` implements `Iterator`, `ExactSizeIterator` and
`FusedIterator`. It visits [occupied slots](../tests/conformance/std_hashmap/mutable_order.vva)
in insertion order, as [tuples](../tests/conformance/std_hashmap/map_lending.vva) of a key and a value.
[Cases](../tests/conformance/map_loops/). Explicit
entry and `IterMut` type annotations include the builder parameter;
the existing lifetime-bearing default-type-parameter boundary remains.
A trait of the program may have a method `into_iter` for `&mut HashMap` or
`&mut BTreeMap`. Rust prefers its own conversion there, so the method call is
[refused](../tests/conformance/map_loops/reject_own_into_iter_hash.vva); a
[path that names the trait](../tests/conformance/map_loops/own_into_iter.vva) selects it.

Shared `map[&key]` indexing selects the canonical ordinary `std::ops::Index`
implementation and traps when the key is absent. The returned view borrows the
map; mutating the map while that view is live refuses. The receiver is evaluated
and borrowed before the key expression, each once. A mutable reference key is
shared-reborrowed for map indexing. Both [HashMap](../tests/conformance/library_impls/hash_index.vva)
and [BTreeMap](../tests/conformance/library_impls/tree_index.vva) implement `Index<&Q>`.
A bound requiring [`Index<&mut Q>`](../tests/conformance/library_impls/reject_hash_index.vva)
still fails. An [explicit mutable-key implementation](../tests/conformance/library_impls/index_coerce.vva)
on a user type receives the mutable key.
Unresolved integer literal queries use the
integer stored-key type when matching the known receiver leaves only the
reflexive Borrow implementation. Every query still requires its declared
Borrow proof.
The key can have any type that `get` takes, such as a slice for Vec keys or `&&str`
for `&str` keys ([cases](../tests/conformance/map_index_keys/keys.vva)). Primitive array, Vec and slice
indexing retain their existing paths. An untyped index whose receiver contract
remains unresolved retains the existing `usize` context for those built-in
sequences. A nominal receiver whose type inference learns late, such as a clone,
selects like an annotated one: its only Index implementation, or the `i32` one for
an unsuffixed literal key when there are several. If the receiver is still unknown
when that default applies, lowering requires a receiver or key annotation rather
than choosing an implementation from the sequence default. Other missing
Index implementations name the receiver in the refusal. Range syntax keeps the
existing built-in view rules; nominal range indexing remains unsupported.
As in Rust, no map implements `IndexMut`; use `get_mut` or an entry method. No hash-table
operation adds checker authority.

### Borrowed formatting arguments

`format_args!` evaluates each argument once in written order and produces
`std::fmt::Arguments<'a>`. Construction does not render values or allocate:
nonliteral arguments live in a stack environment of shared references, paired
with a checked deferred formatter. Literal-only arguments retain static text.
Arguments are Copy and Clone; copying or forwarding them preserves the original
loans. Moving, mutating or destroying a borrowed owner while the Arguments value
remains live is refused. Direct let initializers extend formatting temporaries
through the binding scope; ordinary function calls do not confer this extension.
A formatted value cannot return a descriptor borrowing its local environment.

Display and Debug render the same deferred text through ordinary source traits.
`std::fmt::format`, `std::fmt::write` for String, and String/Formatter
`write_fmt` accept Arguments. The supported format specifications are the same
as format!/write!: width, precision and the existing display/debug/radix options.
Errors stop later formatting, while format! traps on a formatting error. Rendering
may allocate through the existing String implementation. Formatting encoding
remains in source, with no byte inspection, output capability or ambient effect.

The source builtin concat! folds string and character literals, including nested
concatenations, empty input and trailing commas, into static text. Numeric, boolean
and byte literals are outside this bounded concatenation contract. Macro-produced
format strings require explicit named arguments; implicit capture remains limited
to literal tokens. Parenthesized format strings refuse as in Rust.

`stringify!(name)` gives one identifier or number as static text, also inside
`concat!` and for an `ident` or `tt` capture. Longer token lists and `expr`
captures refuse with `E_UNSUPPORTED_MACRO`.
[Example](../tests/conformance/pass/stringify_name.vva)

Macro captures follow the format literal's syntax context, including forwarded
literals. Exact origin replay binds the builtin kind, normalized arguments,
literal and capture context to input bytes. Deferred helper identities use source
expression identities, not byte offsets; checked edits recompute their bodies.
The existing reference-completeness rule conservatively refuses renames around
implicit captures; explicit argument references and body replacement stay checked.
The current incremental frontend checkpoint conservatively declines inputs with
format_args because it does not serialize generated helper state.

`as_str()` returns Some for literal-only construction and None for deferred
arguments. Its declared result conservatively carries the Arguments input
lifetime, rather than Rust's static result lifetime: static nominal reference
fields are outside the current source contract. An attempted static extraction
therefore remains a located refusal. Arguments are not Send, Sync or Data;
arbitrary Write sinks retain their existing boundary. A
[width or precision argument](../tests/conformance/format_counts/) is a `usize` or
a reference to one. Dynamic counts above 65,535 trap after argument evaluation
and before any formatting, even for unused `format_args!` values.
A precision applies to floats and
truncates text to that many characters; integers ignore it, as in Rust.

Option/Result also provide map, map_or/map_or_else, and_then/or_else/unwrap_or_else;
Option has filter and Result map_err. Option/Result inspect and Result inspect_err lend
the selected payload to a callback and return the whole value; Result flatten removes one
level when both error types agree
([case](../tests/conformance/library_slice4/option_result_observers.vva)).
Option and Result iterate zero or one payload by value, through `iter`/`iter_mut`, or in a
loop over a reference; an Err yields nothing
([case](../tests/conformance/library_slice4/option_result_iterators.vva)).
Both `Option::iter` and iteration over `&'a Option<T>` produce
[`std::option::Iter<'a, T>`](../tests/conformance/library_slice4/named_option.vva).
Cloning this iterator copies the shared reference. The payload can lack `Clone`.
A [function passed to `flat_map`](../tests/conformance/library_slice4/named_option_flat_map.vva)
can name the iterator in its return type.
Option and Result `as_deref`/`as_deref_mut` lend the payload's `Deref` target. Result adds
`expect_err`, `copied`, `cloned` and ordering, in which every Ok precedes every Err
([case](../tests/conformance/library_slice4/option_result_deref.vva)).
The direct `str::to_string` method supplies
the library `String` type during inference. A closure can borrow a local initialized
with that method, or return its result as in `map_err(|_| "invalid".to_string())`.
[Closure inference cases](../tests/conformance/pass/closure_text_result.vva).
String ordering/from conversion, scalar
ASCII helpers and min/max are ordinary source conveniences, not general trait evidence.
[Formatting case](../tests/reference/formatting.vva).

Iteration resolves source `Iterator::Item`, `next` and `IntoIterator` evidence.
As in Rust, an `IntoIterator` implementation states `Item` and `IntoIter`, and the
iterator must [yield that Item](../tests/conformance/trait_resolution/reject_iterator_item_mismatch.vva).
`I: IntoIterator<Item = T>` works as a bound, a `where` clause, a supertrait and an
`impl` argument, and `I::Item` names the item ([case](../tests/conformance/trait_resolution/iterator_item_bound.vva)).
The item of a loop over such an `I` [has that type at once](../tests/conformance/trait_resolution/loop_item_closure.vva),
also for a closure that takes it.
A [bound on the iterator](../tests/conformance/trait_resolution/iterator_item_sibling.vva)
such as `I::IntoIter: DoubleEndedIterator` keeps the item type stated on `I`.
In general, a projected `where` target inherits the
[equalities declared for that member](../tests/conformance/trait_resolution/sibling_where_target.vva)
with the other bindings of the same trait application in scope.
[Conflicting bindings](../tests/conformance/trait_resolution/reject_iterator_item_sibling.vva) are refused.
A bound on the iterator alone, `I::IntoIter: Iterator<Item = T>` or `IntoIter = X`,
gives [the items of a loop](../tests/conformance/trait_resolution/iterator_written_first.vva)
and leaves `I::Item` [a type of its own](../tests/conformance/trait_resolution/reject_item_beside_iterator.vva), as in Rust.
A bound that gives an item with views, such as `I: Iterator<Item = &'a T>`, gives them for `'a`
whatever the iterator is. They can be [kept, returned and stored](../tests/conformance/member_slots/shared.vva)
for `'a`, not for [another lifetime](../tests/conformance/member_slots/reject_other_lifetime.vva). The same holds for
[exclusive views](../tests/conformance/member_slots/exclusive.vva), for any trait with an associated type, and when
a definition [hands them on](../tests/conformance/member_slots/handed_on.vva) to another one. A closure that must
[return such a view](../tests/conformance/member_slots/closure_returned.vva) can return a capture or its argument
that lives as long, and [no other](../tests/conformance/member_slots/reject_closure_capture.vva).
When a move closure consumes an iterator and a fallback item, a result written with the
[item lifetime](../tests/conformance/member_slots/exclusive_closure_result.vva) or as
[`I::Item`](../tests/conformance/member_slots/exclusive_closure_associated.vva) keeps both possible sources
borrowed until its last use. This protects the [iterated data](../tests/conformance/member_slots/reject_exclusive_closure_data.vva)
and the [fallback](../tests/conformance/member_slots/reject_exclusive_closure_fallback.vva).
Two traits with a member of one name [keep their lifetimes](../tests/conformance/member_slots/reject_other_trait.vva).
What stands for a view of a member [must outlive it](../tests/conformance/member_slots/reject_outlived_item.vva), and
[may live longer](../tests/conformance/member_slots/outlived.vva).
Every `Iterator` is an `IntoIterator` that converts to itself, including a user
type and a parameter with only an `Iterator` bound
([case](../tests/conformance/library_slice4/iterator_converts.vva)). The library
states this once, as `impl<I: Iterator> IntoIterator for I`. Selection considers
that header last, so sequences keep their own conversions, and a type with both an
`Iterator` and an `IntoIterator` implementation is
[refused as an overlap](../tests/conformance/trait_resolution/reject_iterator_conversion.vva).
An iterator can also start a
[`for` loop](../tests/conformance/trait_resolution/direct_iterator.vva) directly.
A method named `next` alone supplies no such evidence.
Collection for holds iterable temporaries in an outer match, loops over next and
binds each item with an irrefutable let. Non-unit bodies/refutable patterns reject;
break/continue/return/exhaustion preserve item/iterator cleanup. Numeric ranges
share binding machinery. No iteration IR operation or nominal-name shortcut exists.
Shared Vec/slice/map/set and owned Vec/Option/map/set/fixed-array iteration are
supported. An element view belongs to the collection, not to the loop, so a method
can keep or return one from `for field in &self.fields`
([case](../tests/conformance/pass/method_loop_returns_view.vva)).
A shared borrow of an array iterates its elements.

`into_iter()` on a reference takes the conversion written for that reference first,
as Rust does: `(&a).into_iter()` gives `&T` and `(&mut a).into_iter()` gives `&mut T`,
also for a local or a parameter that is a reference. Only `a.into_iter()` gives `T`
([cases](../tests/conformance/trait_resolution/into_iter_reference.vva)).

When the elements of a shared Vec, slice or array hold borrows of their own, the
loop lends them by index as the `&mut` loop below does. So
`for part in row { out.push(T::parse(*part)); }` over `row: &[&'a str]`
[keeps `'a`](../tests/conformance/trait_paths/loop_borrows.vva), which can outlast
the row. Calling `next` on an iterator over such elements by hand still loses it.

`for x in &mut xs` lends each element of a Vec, slice or array in turn. Any
expression of type `&mut Vec<T>`, `&mut [T]` or `&mut [T; N]` works, including a
`&mut [T]` parameter written as `for x in xs`, which moves it. The view is evaluated
once. Each round borrows one element exclusively. A later iteration can
[replace the kept reference](../tests/conformance/mutable_iteration/element_kept.vva)
when that ends the previous loan. The [owner stays borrowed](../tests/conformance/mutable_iteration/element_kept_owner_write.vva)
while the saved reference remains live. A loop that [only sometimes replaces it](../tests/conformance/mutable_iteration/element_kept_sometimes.vva)
is accepted as well.
It lowers to a counted index loop in ordinary checked IR, or to calls of the
iterator's `next` where the body could keep an element. A generic
`I: IntoIterator` parameter takes these types through the iterator that `iter_mut()`
gives
([case](../tests/conformance/mutable_iteration/generic_bound.vva)). A nominal type's own implementation for `&mut Type`
is used as written. [Mutable iteration cases](../tests/conformance/mutable_iteration/).

`for x in [&mut a, &mut b]` lends the written places [in turn](../tests/conformance/listed_views/fields.vva).
An array literal directly in the loop, with `&mut` before at least one element, makes no
array: each element gets a hidden variable, in order, and a counted loop reborrows one of
them per round. The ordinary borrow rules therefore refuse
[one place twice](../tests/conformance/listed_views/reject_same_twice.vva) and any
[use of a listed place](../tests/conformance/listed_views/reject_write_before_break.vva) in
the body, also just before it leaves the loop, as in Rust. An element may leave through
`return` or `break`, and the last one [can be used after the loop](../tests/conformance/listed_views/last.vva).
A variable that holds one while the next round lends its own is refused (E_BORROW), which Rust
accepts. A reference variable in the list is moved, where Rust reborrows it after the first element.
Arrays, Vecs and Boxes of `&mut` as values, and lists of tuples that hold one, are still
refused (E_BORROW).

`iter_mut()` on a Vec, slice or array gives an `Iterator` with `Item = &'a mut T`.
Its items can live side by side, and adapters such as `enumerate` pass them on.
It also has `next_back` and `len`. [`as_slice()`](../tests/conformance/library_slice6/iter_mut_slices.vva)
borrows the unvisited elements for a shared read. While that slice is in use,
the iterator [cannot advance](../tests/conformance/library_slice6/reject_iter_mut_advance.vva)
or [go out of scope](../tests/conformance/library_slice6/reject_iter_mut_expired.vva).
[`into_slice()`](../tests/conformance/library_slice6/iter_mut_into_slice.vva) consumes the iterator
and returns the remaining mutable slice for the original borrow, so
[the owner stays lent](../tests/conformance/library_slice6/reject_iter_mut_owner.vva).
Both methods give an [empty slice after exhaustion](../tests/conformance/library_slice6/iter_mut_exhausted.vva).
A `for` directly over it lowers to the same
counted loop as `for x in &mut xs`, so such loops
[nest](../tests/conformance/library_slice4/iter_mut.vva).
If a variable declared before the loop could keep an item, the loop calls `next`
instead, so [an item may outlive its pass](../tests/conformance/taken/kept_for.vva).
That variable may [name the lifetime](../tests/conformance/taken/kept_named.vva) of the items.
Where the item's type names the borrow of the receiver itself, as `type Out = &'b mut T` for
`&'b mut Rows<'a>`, the item [keeps the receiver lent](../tests/conformance/taken/reject_receiver_region.vva).
You can write such an iterator yourself. Keep the rest in a field of type
`Option<&'a mut [T]>`, take it, split it, and put one part back:

```rust
fn next(&mut self) -> Option<&'a mut T> {
    let rest = self.rest.take()?;
    if rest.is_empty() { return None; }
    let (first, tail) = rest.split_at_mut(1);
    self.rest = Some(tail);
    Some(&mut first[0])
}
```

A generic function can [return a value taken from an option](../tests/conformance/taken/taken_transport.vva)
even when the value is an exclusive reference. The owner [stays borrowed](../tests/conformance/taken/reject_taken_owner.vva)
while that reference is live. Taking another value leaves an [unrelated holder](../tests/conformance/taken/taken_preserve.vva)
available through its original reference.

The compiler checks that the item and the field share nothing. The field must hold
part of the view that it held before, and no local view may still reach that part.
Loops through adapters or `next` [nest](../tests/conformance/taken/nested_next.vva) too.
Some programs that Rust accepts are refused: two items returned as a pair from an iterator that came in by value, a field of type `&'a mut [T]` refilled with `&mut []`, a key and a value of
one entry as two views, a cursor over an owned list or tree, and elements that hold a
reference to their own type. Elements may [own trait objects](../tests/conformance/taken/dynamic_items.vva).
[Accepted and refused cases](../tests/conformance/taken/).
Fixed arrays use the standard by-value implementation; Copy arrays remain
usable afterward, and affine arrays transfer their elements to the iterator.

enumerate/skip/take/zip/chain/cycle are source adapters. chain takes any
IntoIterator with the same Item, including an array or an Option. cycle needs a
cloneable iterator. try_fold and try_for_each stop at the first None or Err. `rev`
works through map, filter, filter_map, chain, take, skip, zip, chars, char_indices,
bytes, and with a char pattern [the split family](../tests/conformance/library_slice6/split_ends.vva),
[`matches` and `match_indices`](../tests/conformance/library_slice6/match_ends.vva). map/filter/filter_map/inspect store the
iterator/callable. filter/inspect borrow fresh items; map/filter_map transfer them.
[`take_while`](../tests/conformance/pass/iterator_take_while.vva) borrows each
item for the predicate and yields the original item while it passes. The first
failure consumes and drops that item and permanently stops polling the source.
[`scan`](../tests/conformance/pass/iterator_scan.vva) owns its initial state and
calls the function once per item with a mutable borrow of the state and the item
by value. It returns the function's `Option` directly. A later `next` can resume
after a callback returns `None`. Both adapters also allow the source to resume
after it returns `None`. Dropping a [scan](../tests/conformance/library_slice4/scan_owner_order.vva)
releases its source, callback and state in that order.

A [chain](../tests/conformance/library_slice4/chain_advance.vva) advances
through its left side before asking the right side for the remaining distance.
On the left, `fuse`, `skip` and nested chains pass the skip to the source.
A repeated value is cloned only when selected. When `nth(0)` reaches a
`skip` with a pending prefix, it leaves that prefix for `next` to consume.

[`flat_map`](../tests/conformance/library_slice3/flat_map_pages.vva) and
[`flatten`](../tests/conformance/library_slice3/flatten_peekable.vva) are lazy.
A call to `next` drops the exhausted inner iterator before requesting another.
A [borrowed fold or advance](../tests/conformance/library_slice4/flatten_row_lifetime.vva)
keeps each inner iterator it opens until the outer iterator supplies its successor or ends.
A [one-shot iterator](../tests/conformance/library_slice4/flatten_one_shot_drop.vva)
drops before its one item reaches the caller. At its first `None` the outer iterator is
[dropped](../tests/conformance/library_slice4/flatten_drops_source.vva), with the function
of `flat_map`, and [not asked again](../tests/conformance/library_slice4/flatten_ended.vva);
a `FusedIterator` stays, as with `fuse`.
The inner sequence may
[borrow the outer item](../tests/conformance/library_slice3/flat_map_borrowed.vva)
or the closure's captures. `peekable` remembers one item, including the end, for
`peek`, `next_if` and `next_if_eq`. From the back that item comes last.
A [reverse fold](../tests/conformance/library_slice4/peek_reverse_fold.vva) with `try_rfold`
consumes a remembered end without polling the source. A [remembered item](../tests/conformance/library_slice4/peek_reverse_stop.vva)
stays available if the fold stops in the tail. Otherwise the fold visits it once and finishes.
[Reverse folds and searches](../tests/conformance/library_slice4/peek_reverse_resume.vva)
with `rfold`, `rfind`, or `fold`, `find` and `try_fold` through `rev` follow the same rule.
A single `next_back` leaves a remembered end in place.
`copied` and `cloned` follow any iterator of shared
references. `FlatMap`, `Flatten` and `Peekable` take Rust's type parameters as
aliases, because a field cannot yet name `I::Item`.
From the back, `flat_map` and `flatten` keep a second inner sequence, and the two
meet when the outer iterator ends.
`&mut I` is an iterator when `I` is one, so `by_ref` lends an iterator to an
adapter and the rest stays with its owner. A method that takes `self` by value,
from a trait implemented for every type with some bound, consumes such a
reference and not the iterator behind it.
`it.by_ref().last()` [exhausts the owner's iterator](../tests/conformance/library_slice5/borrowed_last_references.vva).
An item that is a reference [outlives the adapter](../tests/conformance/library_slice5/lent_adapter_item.vva)
in `it.by_ref().skip(1).next()` and the next call on `it`.
With a closure in the adapter, as in `map` or `filter`, it can also be
[what the closure captured](../tests/conformance/library_slice5/lent_adapter_closure.vva), so
[that has to live as long](../tests/conformance/library_slice5/reject_lent_adapter_capture.vva).
A borrowed `iter_mut` [hands its exclusive items on](../tests/conformance/library_slice4/by_ref_items.vva):
to `for x in it.by_ref()`, to `take` or `next_back` through `by_ref`, and to a function.
An adapter that stores an item, such as `peekable` or `flatten`, still refuses
exclusive ones, and so do `max`, `reduce` and `last` through an adapter, which keep one
across a pass.
A type that is not an iterator can still define `IntoIterator` for `&mut` of
itself; [one that is](../tests/conformance/library_slice4/reference_conversion_overlap.vva) cannot, as in Rust.
[Cases](../tests/conformance/library_slice4/iterator_ends.vva) ·
[method choice](../tests/conformance/library_slice4/reference_by_value.vva)
`skip_while`, `map_while`, `step_by`, `nth`, `last`, `reduce`, `partition`,
`rposition`, `std::iter::once` and `std::iter::repeat` follow Rust. `step_by(0)`
traps. [Cases](../tests/conformance/library_slice3/adapters.vva)
On [empty input](../tests/conformance/library_slice4/iterator_reduce_cleanup.vva),
`reduce` drops the operation before the source, as it does after a fold.
`rposition` [reads the length once](../tests/conformance/library_slice4/iterator_rposition_len.vva)
before searching from the back. Like `try_rfold`, it consumes
[a remembered end](../tests/conformance/library_slice4/iterator_rposition_peek.vva) in a peekable iterator.
On `repeat(value)`, [skipping](../tests/conformance/library_slice4/repeat_skip.vva)
to the item at index `n` clones only the selected value. An intervening
`map` still runs on each skipped item.
On [`step_by(width).nth(n)`](../tests/conformance/library_slice4/step_by_nth.vva),
the first call takes the initial item separately. It asks the source for the
remaining distance in one `nth` call when that distance fits in `usize`.
Each call stops at the first `None`.

[`cycle`](../tests/conformance/library_slice4/cycle_skip_clones.vva) and
[`flatten`](../tests/conformance/library_slice4/flatten_skip_clones.vva)
pass skips to each source they visit. A [fold after `skip(n)`](../tests/conformance/library_slice4/skip_fold_clones.vva)
first takes and drops the last item of a nonempty skipped prefix.
A failed `next` uses one position in `take(n)`. A [fold or advance](../tests/conformance/library_slice4/take_pause.vva)
uses one per yielded item. [Counting a zero-length prefix](../tests/conformance/library_slice4/take_count_zero.vva)
leaves the source alone. A reverse fold checks the [length once](../tests/conformance/library_slice4/take_fold_length.vva)
and [discards the tail](../tests/conformance/library_slice4/take_fold_tail.vva) before its first callback.
On a reversed iterator, `count` and `last` use a reverse fold. This affects
[when items drop](../tests/conformance/library_slice4/reversed_take_cleanup.vva)
and [which empty string slice a spent range selects](../tests/conformance/library_slice4/reversed_string_range.vva).

A [consuming zip fold](../tests/conformance/library_slice4/zip_fold_poll.vva)
on two arrays stops at the shorter length. A borrowed fold can poll the left
side once more when the right side ends. On indexed sources, `nth` [discards
each side separately](../tests/conformance/library_slice4/zip_nth_order.vva).
From the back, `zip` [reads both lengths once](../tests/conformance/library_slice4/zip_back_length.vva)
per call and runs the [skipped prefix](../tests/conformance/library_slice4/zip_skip_prefix.vva)
when it reaches index zero.
Character [case mappings](../tests/conformance/library_slice4/char_case_zip.vva)
support indexed access, including the [drop order of skipped pairs](../tests/conformance/library_slice4/char_case_zip_nth.vva).
A [half-open character range](../tests/conformance/library_slice4/char_range_zip.vva)
has an exact length for a consuming fold. With that range on either side,
`zip().next()` still polls the left side before checking the right.

The shared iterator of a slice, an array or a Vec gives [what is left](../tests/conformance/library_slice6/iter_as_slice.vva)
with `as_slice`. An owning iterator does not store its items as one slice and has no such method.

`Iterator::size_hint` is a provided method that returns `(0, None)`. Library
iterators and adapters give Rust's bounds, and a program's own `size_hint` passes
through adapters. On [empty text](../tests/conformance/library_slice4/empty_ascii_hint.vva),
`split_ascii_whitespace` starts with an upper bound of one. The first call to
`next` or `next_back` returns `None` and lowers the bound to zero.
[`String::drain`](../tests/conformance/library_slice4/string_drain_hint.vva)
uses the remaining UTF-8 byte count like `chars`.
[`str::escape_default`](../tests/conformance/library_slice4/string_escape_hint.vva)
counts only the characters left in an escape in progress. The count is exact
when no further input remains.
`flatten` and `flat_map` [know](../tests/conformance/library_slice6/flatten_hints.vva)
the fixed size of arrays and that an Option, a Result or `once` gives at most one item.
For [array iterators of length zero or one](../tests/conformance/library_slice4/flatten_one_shot_hints.vva)
and `empty`, the upper bound comes from the outer iterator.
The set operations do not narrow by how the two sets overlap. `fuse` ends for good at the
first `None` and drops its source there. A source that is a `FusedIterator` promises this itself, so `fuse`
[keeps it and asks it again](../tests/conformance/library_slice4/fuse_forwards.vva), as in Rust. `nth_back`, and `next_back` and `len` on
`peekable`, `step_by` and `fuse`, need the same source traits as in Rust.
[Reverse consumption](../tests/conformance/library_slice4/reverse_consumption.vva)
includes the unused tail on an out-of-bounds `take(n).nth_back(i)` and the short
gap left after the last step of `step_by`. Calling `take(0).next_back()` leaves
the source untouched. The [first forward step](../tests/conformance/library_slice4/step_by_first.vva)
of `step_by` calls `nth(0)` on its source. On a reversed `take` whose prefix is
empty, this consumes the tail even when the step returns `None`.
A source of your own is
[asked as often as in Rust](../tests/conformance/library_slice4/nth_back_calls.vva).
The items that `nth_back` skips in a Vec, an array or a VecDeque
[are dropped](../tests/conformance/library_slice4/skipped_from_back.vva) from the front to the back.
`take(n)` drops [in Rust's order](../tests/conformance/library_slice4/reverse_take_order.vva) as well.
On [`repeat_n`](../tests/conformance/library_slice4/repeat_n_skip.vva), `nth` and
`nth_back` skip positions without cloning. The last remaining item is the original
value. Calling `last()` directly on the iterator also returns it without cloning.
Counting a reversed, borrowed or boxed iterator produces each item. For example,
`rev().count()` [drops the items in reverse order](../tests/conformance/library_slice4/reverse_count_order.vva).
After `peek`, `last`, `count` and `nth`
[drop](../tests/conformance/library_slice4/peeked_drop_order.vva) the item already looked at after those behind it.
[`count`](../tests/conformance/library_slice4/peek_count_owner.vva) and
[`last`](../tests/conformance/library_slice4/peek_last_owner.vva) release the source
before discarding a cached item.
`is_sorted`, `is_sorted_by` and `is_sorted_by_key` work on iterators, slices, Vec
and arrays; a pair without an order, such as NaN, is not sorted.
[Cases](../tests/conformance/library_slice4/iterator_bounds.vva)

`eq`, `ne`, `cmp`, `partial_cmp`, `lt`, `le`, `gt` and `ge` compare two sequences
item by item and stop at the first difference. Both sides need the same item type;
Rust also accepts `PartialEq` and `PartialOrd` between two types here and in
`next_if_eq`. A trait method that takes `self` comes before a builtin comparison,
which borrows its receiver. So `(0..3).eq(0..3)` compares items, and `a.eq(b)`
between two `&Range` values compares the ranges.
Behind `&mut` the reference itself is the receiver, as in Rust. `&mut I` is an
iterator, so `a.by_ref().eq(b.by_ref())`
[compares items](../tests/conformance/method_forms/exclusive_iterator_comparison.vva). For other types `r.eq(&other)` compares two references:
[`other` is one too](../tests/conformance/method_forms/exclusive_comparison.vva), and
[a plain value is refused](../tests/conformance/method_forms/reject_exclusive_eq.vva).
For `eq` and `ne`, when both sources guarantee an exact upper bound or a length
above `usize::MAX`, different upper bounds [leave both iterators unread](../tests/conformance/library_slice4/iterator_eq_unread.vva).
This includes [ranges, arrays and maps over them](../tests/conformance/library_slice4/iterator_eq_sources.vva).
An [exact hint from a user iterator](../tests/conformance/library_slice4/iterator_eq_lengths.vva)
alone gives no such guarantee. Ordering comparisons still walk the common prefix.
[Cases](../tests/conformance/library_slice4/iterator_compare.vva)

A type parameter fixed by an associated type or a callable result carries the
origins of the inputs that determine it. In
`fn fill<I: Iterator>(out: &mut Vec<I::Item>, from: I)` the vector may therefore
[keep views from the iterator](../tests/conformance/library_slice3/extend_borrowed.vva),
and the caller keeps those loans.

[`std::iter::successors`](../tests/conformance/pass/iterator_successors.vva)
starts with an optional item. Each successful poll computes the next option from
a shared borrow of the current item before yielding it. Once empty it stays empty.
[`from_fn` and `repeat_with`](../tests/conformance/library_slice6/from_fn.vva) call their
closure once per item. [`once_with`, `empty`, `repeat_n`](../tests/conformance/library_slice6/single_items.vva)
and the functions `zip` and `chain` follow Rust.
[`RepeatN<T>`](../tests/conformance/library_slice4/repeat_n_fuse.vva) implements
`FusedIterator` for `T: Clone`. A fused map over it keeps its closure after exhaustion.
[`find_map`](../tests/conformance/pass/iterator_find_map.vva) consumes items
until a callback returns `Some` or the source returns `None`. The caller can
resume the iterator after the search.

[`min` and `max`](../tests/conformance/pass/iterator_extrema_ord.vva) require
`Ord` on the items. The [comparator forms](../tests/conformance/pass/iterator_extrema_compare.vva)
`min_by` and `max_by` compare the current choice with each candidate in that order.
[`min_by_key` and `max_by_key`](../tests/conformance/pass/iterator_extrema_key.vva)
compare ordered keys extracted from borrowed items. All six consume the iterator,
return `None` for empty input and otherwise return the selected item. Ties keep
the first minimum and the last maximum.
For a nonempty input, the [key forms](../tests/conformance/library_slice4/extrema_key_drop.vva)
drop the key function and then the source before dropping the winning key.
For empty input they drop the source first.

For slices and Vec, [`get`](../tests/conformance/pass/iterator_predicates.vva)
accepts a `usize` index or a `start..` suffix. The index must be less than
the length. A suffix starting at the length returns an empty shared slice.
Either form returns `None` past its upper bound.

Slices and Vec provide [`partition_point`](../tests/conformance/pass/slice_partition_point.vva).
Given a true prefix followed by a false suffix, binary search returns the length
of the prefix. The elements need no ordering.

`fold`, `for_each` and `count` consume items in order until the first `None`.
`fold` owns the accumulator.

The result type or an explicit argument such as `collect::<Vec<char>>()`
selects the destination for `collect`. This includes the type of a
[field being assigned](../tests/conformance/trait_resolution/collect_mapped_assignment.vva)
after evaluating a mapped iterator. The iterator item can supply the missing
element type in [`Vec<_>`](../tests/conformance/pass/iterator_predicates.vva).
The destination types the untyped numbers in the items, also through the
implementations of `Result` and `Option`: with `Result<Vec<usize>, E>` a closure
can return `Ok(0)` ([cases](../tests/conformance/open_literals/collected.vva)).
[Vec and String](../tests/conformance/pass/iterator_collect_text.vva)
preserve order. [Borrowed items](../tests/conformance/container_views/collect_lines.vva)
in a Vec keep their source borrowed while the views are live.
String accepts `char`, [`&char`](../tests/conformance/library_slice5/string_from_char_refs.vva), [`&str` and `String`](../tests/conformance/library_slice3/collect_text.vva)
items. `Option<C>` and `Result<C, E>` collect
[optional](../tests/conformance/library_slice3/collect_option.vva) and
[fallible](../tests/conformance/library_slice3/collect_result.vva) items into
any destination `C`. The [destination decides how far to read](../tests/conformance/iterator_sum/collect_prefix.vva).
The first `None` or `Err` it encounters ends collection and becomes the result.
If it stops earlier, collection succeeds. With `by_ref()`, the caller keeps the
[unread items](../tests/conformance/iterator_sum/collect_prefix_drop.vva),
including any later failure. This also works for
[borrowed items](../tests/conformance/iterator_sum/collect_prefix_views.vva)
and [mutable items](../tests/conformance/iterator_sum/collect_poll.vva).

After a [failed item](../tests/conformance/iterator_sum/collect_after_failure.vva),
each further call to `next()` by the destination returns `None` without
reading the source. With Rust 1.101.0 those calls can consume later items
and replace the first error. If the source iterator itself returns `None`,
both languages allow a later call to yield another item.

When [the error type `E` contains a view](../tests/conformance/iterator_sum/collect_view_error.vva),
valvalia still buffers successes until the first error or the end of the input
to keep the error's origin separate. It returns that error directly or calls
`C::from_iter` with the buffered items. This differs from Rust for destinations
that stop early.

[BTreeSet and HashSet](../tests/conformance/pass/iterator_collect_set.vva)
discard duplicates. `BTreeSet::from_iter` also infers the set element type
from its input. HashMap and [BTreeMap](../tests/conformance/pass/collect_ordered_map.vva)
accept key-value pairs and keep the last value for a repeated key. Each destination implements `FromIterator<Item>` for
the item it accepts. A [custom destination](../tests/conformance/trait_resolution/collect_borrowed.vva)
can consume borrowed items without storing them; it writes
`fn from_iter<I: IntoIterator<Item = T>>(items: I) -> Self` as in Rust. The iterator itself only
needs `Iterator`. The free function `std::iter::collect`
returns a Vec.

A collector can [ask for a size hint](../tests/conformance/library_slice4/iterator_collect_hints.vva).
For an ordinary source, Vec, VecDeque, BinaryHeap and the ordered collections
first obtain one item. If there is one, they ask how many more to reserve.
HashMap, HashSet, [String from characters](../tests/conformance/library_slice4/iterator_string_hints.vva)
and `unzip` ask before the first poll. These calls can
[affect later items](../tests/conformance/library_slice4/iterator_hint_items.vva).
The number of later requests can depend on allocation. Vec does not record
spare capacity, so growth in `extend` and splicing at the end can omit a
request Rust would make.

Range values call ordinary source constructors in std::range, with each written endpoint evaluated once. Range, RangeFrom and RangeInclusive implement source Iterator/IntoIterator for all twelve integer types. An inclusive maximum is returned once before exhaustion. Range indexing keeps its existing borrowed-view rules, and directly bounded numeric for ranges keep their endpoint semantics. [Consumer cases](../tests/reference/iterator_consumers.vva).

Primitive `sum` and `product` combine items left to right with ordinary `+` and
`*`. For integers up to 64 bits, the first overflowing partial result traps
with `R0001` in both `--debug-assertions` modes, as in Rust with
`-C overflow-checks=yes`. [Wide integers](#wide-integers) trap with assertions
on and wrap with them off. For modular arithmetic, use `fold` with
`wrapping_add` or `wrapping_mul`. To return `None` on overflow,
[fold an `Option`](../tests/conformance/iterator_sum/overflow_folds.vva) with
`checked_add` or `checked_mul`.

The result type is selected by turbofish or by an expected type.
`std::iter::Sum` and `Product` are implemented for all twelve integer types,
f32 and f64, over owned and borrowed items. Empty input gives 0 and 1, and
float sums start from -0.0 as in Rust 1.97. The result can differ
from the item type. For example, `impl Sum<u8> for Count` supports both
`values.sum::<Count>()` and `<Count as Sum<u8>>::sum(values)` for an
iterator of bytes. `Option<T>` and `Result<T, E>` [sum and multiply](../tests/conformance/iterator_sum/options_and_results.vva)
items of the same form wherever T does. The first `None` or `Err` is the result.
As with `collect`, [extra calls to `next()`](../tests/conformance/iterator_sum/reduce_after_failure.vva)
by a custom reduction leave the tail unread, even where Rust 1.101.0 resumes.
An overflow before the failure [still traps](../tests/conformance/iterator_sum/trap_before_error.vva).
An error type that holds a view, `&'static str` among them, is refused here
(`E_BORROW`), though Rust accepts it: use an owned error, or collect into
`Result<Vec<_>, _>` and sum that. A [borrowed item implementation](../tests/conformance/iterator_sum/borrowed_items.vva)
such as `impl<'a> Sum<&'a Row> for Total` takes an iterator by value and returns
`Self`. Its `Iterator<Item = &'a Row>` bound uses the [same lifetime](../tests/conformance/iterator_sum/reject_borrowed_item_region.vva)
as the trait argument. That lifetime is quantified independently of the receiver.
The result type of a sum or product
[types unsuffixed items](../tests/conformance/iterator_sum/open_items.vva), as in
`(1..6).sum::<i64>()`. [Sum cases](../tests/conformance/iterator_sum/).

any/all borrow the iterator mutably, pass items by value to FnMut and stop at a
decisive result/None; empty answers are false/true. Iteration resumes after that
consumed item; callbacks/captures drop on return and remaining items stay owned.
find borrows predicate inputs and returns the matching owned item; position
consumes and returns an index. Receiver evaluation precedes callback construction.
Owned temporary receivers, including projected/indexed values, are writable without
making named bindings or shared references mutable.
[Iterator/Option case](../tests/reference/iterator_options.vva).

### Core facade and integer contracts

An unshadowed external `core` root selects the source core facade. Lexically
declared modules, aliases and generic parameters keep their own identities.
The facade reexports `borrow`, `cmp`, `fmt`, `iter`, `marker`, `mem`,
`num`, `option`, `result`, `slice`, `str` and its prelude; its `ops`
module exposes the admitted range contracts. This namespace is a source graph
over the same library declarations used by `std`.

Every integer width has `abs_diff`, `pow` and `checked_pow`. Signed widths add
`unsigned_abs` and `signum`. Unsigned widths add `div_ceil`, `is_multiple_of`
and `next_multiple_of`. `pow` multiplies with ordinary `*` and forms no unused
square. `next_multiple_of` rounds up with ordinary `+` and traps with `R0002`
for a zero divisor. For both methods, overflow traps with `R0001` in either
debug assertion mode at widths up to 64 bits. For [128-bit integers](#wide-integers),
overflow traps with debug assertions on and wraps with them off.

`clamp` accepts any `Ord` value and traps on an empty range.
`bool::then_some` and `then` return an `Option`.
[Cases](../tests/conformance/library_slice3/integers.vva)

`cmp::Reverse` exchanges the operands of its field's order, so a `BinaryHeap`
of [reversed costs](../tests/conformance/library_slice3/reverse.vva) pops the
least first.

`Borrow<T>` and `BorrowMut<T>` provide same-value borrowed projections.
`cmp::min/max` and the prelude's `ScalarOrder::cmp` use the ordinary `Ord`
contract. Dot calls to `cmp` compare borrowed values and return
`cmp::Ordering`. The address values use their existing derived ordering.
`Ordering::then` uses its second value on equality. `Ordering::then_with`
calls its callback once on equality. The qualified builtin `Ord::cmp` path
remains unsupported.

`concat` and `join` take [every element that can be borrowed](../tests/conformance/method_forms/rows_by_borrow.vva)
as text or as a slice, through `Borrow<str>` or `Borrow<[T]>`. Text gives a
`String`, rows give a `Vec<T>`. `join` puts text between pieces of text, also
empty ones, and one element or a slice of elements between rows. Elements that
can be borrowed as both [leave the call open](../tests/conformance/method_forms/reject_open_concat.vva).
Both methods call `Borrow::borrow` once per input element, so a counter in
`borrow` may record fewer calls than in Rust 1.101, which can borrow an
element twice.
The heap-view rules still govern the construction of any sequence containing
references. The source trait takes its unsized separator parameter by reference.

`mem::drop/replace/take`
compose the existing ownership operations, with `take` requiring `Default`.
The facade does not introduce a public layout-inspection or raw-memory API.
`NonZeroUsize::new` rejects zero and `get` returns its stored value; its field
is private. Copy, Clone, comparisons, Display and Debug use that checked value.
Its source representation carries no Rust niche or external ABI claim.

Primitive `MIN/MAX/BITS` paths for the twelve integer types select typed constants
from the source integer module. The primitive must be written directly to use
this library mapping. A local
module or generic parameter named `usize` prevents the primitive shortcut.
An absent integer library refuses the spelling rather than supplying a hidden
value. The source `SaturatingArithmetic::saturating_add` implementations use
checked addition and the corresponding typed limit on overflow.
`BITS` is a `u32` width (64 for pointer-sized integers on the current target).
All twelve types support bit counts, leading and trailing zero/one counts,
bit reversal, byte swapping and circular rotations. Counts are `u32`,
signed receivers use their exact-width two's-complement patterns, and
rotations reduce their `u32` amount modulo the receiver width.

### Primitive method selection

For the twelve integer types, f32, f64, bool and char, stable inherent members follow the
[Rust receiver search order](https://doc.rust-lang.org/reference/expressions/method-call-expr.html):
try the receiver, its shared borrow and its exclusive borrow at each dereference
level. An inherent member wins over a trait only at the same receiver position.
Thus a trait `rotate_left(&self, ...)` on an explicitly shared integer can win
before the integer's by-value inherent method. Higher-priority trait defaults and
reference implementations use the existing trait selection and loan checks.

The grouped name/signature inventory is the stable Rust 1.97 primitive API;
nightly and later additions are not reserved. Integer signedness and the u8
ASCII members remain distinct. i128 and u128 use the same grouped inventory;
f32 members come from the checked source library listed under
[single-precision floats](#single-precision-floats). Existing direct operations and the exact
source CheckedArithmetic, IntegerBits, SaturatingArithmetic, ByteAscii, CharMethods, EuclidArithmetic
(`div_euclid`, `rem_euclid` and their checked forms) and IntegerBytes1/2/4/8/16
(`to_le_bytes`, `to_be_bytes`, `to_ne_bytes` and the matching `from_*_bytes`;
usize and isize use the 64-bit little-endian target), IntegerPower, IntegerRadix
(`from_str_radix`, which panics for a radix outside 2 to 36) and
UnsignedIntegerOffsets (`checked_`/`saturating_`/`wrapping_add_signed`) declarations provide
implemented behavior; a same-spelled user trait cannot become one of those
providers. No arithmetic body or checked-IR operation is added by lookup. These source providers also
admit type-qualified calls such as `i32::checked_add(40, 2)` and
`u8::is_ascii_digit(&byte)`, with the same declaration identity and signature.

A missing inherent member gives a located `E_UNSUPPORTED` naming `Type::member`
instead of selecting a lower-priority user trait. Incompatible arguments do not
restart lookup. The same boundary applies to type-only associated calls; an
associated function without self does not reserve a dot-call name. Explicit
`<Type as Trait>::member(...)` remains intentional trait selection, and a generic
call retains its definition-time trait choice after specialization. Primitive
aliases keep primitive identity in values and argument types; nominal lookalikes
keep their own identity. A type alias used as an associated receiver, such as
`type Wide = i128; Wide::from(42i64)`, retains the pre-existing nominal-constructor
path limitation, also present for narrow integers. Write the primitive receiver
directly, such as `i128::from(42i64)`.

`Bound`, `Range`, `RangeFrom`, `RangeTo`, `RangeToInclusive`,
`RangeFull` and `RangeInclusive` are ordinary source values. All six range
forms implement `RangeBounds<T>`. `contains` compares values of the same
`T: PartialOrd`. It compares the lower bound to the item first. Only if
that test passes does it look up the upper bound and compare the item to it.
[Cases](../tests/conformance/written_order/range_bounds.vva).
[`RangeInclusive` debug formatting](../tests/conformance/std_values/inclusive_debug.vva)
prints the current endpoints with `..=` between them. It forwards formatting
flags to both endpoints. A successful step moves the corresponding endpoint
past the value returned. [Skipping with `nth` or `nth_back`](../tests/conformance/std_values/inclusive_skip.vva)
moves it past the requested position even when that position lies beyond
the other endpoint. An already empty range stays unchanged.

Usually the endpoints cross when the range runs out. At a [scalar limit](../tests/conformance/std_values/inclusive_limits.vva),
integer endpoints wrap and character endpoints stop at the last valid scalar
in that direction. In this case the range records exhaustion separately,
prints ` (exhausted)` and excludes its start as the upper bound. Further
iteration yields nothing. Unbounded integer ranges keep the scalar arithmetic
policy, including checked wide debug-mode steps.

For an inclusive range, a poll [moves the requested end](../tests/conformance/library_slice4/iterator_range_bounds.vva)
one place past the item. Even an unsuccessful `nth` on a nonempty range can
[change the slice it indexes](../tests/conformance/library_slice4/iterator_range_slice.vva).
Moving outside the type [wraps integers](../tests/conformance/library_slice4/iterator_range_wrap.vva)
or [stops at the last scalar in that direction](../tests/conformance/library_slice4/iterator_range_chars.vva)
and marks the range exhausted. A [fold](../tests/conformance/library_slice4/iterator_range_consumers.vva)
can instead mark its last item consumed with both ends still on that item.
Use `is_empty()` to test for exhaustion. Rust leaves the endpoint values
unspecified once the range is exhausted.
On an unbounded character range, `next()` [traps](../tests/conformance/library_slice4/char_range_overflow.vva)
when advancing past `char::MAX`, before it can return that scalar.

`core::slice::Iter<'a, T>` names the existing shared slice iterator.
The `std::slice` and `core::slice` paths also expose
[`Chunks`, `ChunksExact`, `RChunks`, `RChunksExact` and `Windows`](../tests/conformance/library_slice4/named_chunks.vva)
and [`ChunksMut`, `ChunksExactMut` and `RChunksMut`](../tests/conformance/library_slice4/named_chunks_mut.vva).
Each takes a lifetime and an element type.
`Copied<Iter<'a, T>>` requires `T: Copy`; `Cloned<Iter<'a, T>>` invokes
`Clone` for each yielded element. Both adapters retain the source borrow.
The current adapters cover this concrete iterator family; arbitrary borrowed-item
iterator families need their own proof. `str::CharIndices` reports UTF-8 byte
offsets paired with Unicode scalar values. `str::FromStr` has an associated
error type and admits user implementations; the twelve integer implementations
use checked decimal decoding, including both full 128-bit ranges.

### Phantom ownership markers

The frontend authenticates the canonical zero-field `PhantomData<T: ?Sized>`
declaration and its unconditional derived value traits. Its nominal application
retains `T` in source inference, generic obligations and type-outlives analysis.
Copy, Clone and comparisons do not require those traits on `T`; Send and Sync
require the corresponding proof for `T`. A marker does not contain or destroy
a value of `T`.

Storage uses a distinctly named instance of the existing zero-length
`[(); 0]` representation. The existing native and independent unit layouts
therefore give it zero bytes and alignment one, independently of `T`.
No trusted IR type, operation, layout rule or runtime field is added. Source
construction, pattern coverage, matching and coercion preserve the nominal
application: an array literal, array method, array trait implementation, index
or slice coercion cannot acquire a marker or its source contracts.

Reference-bearing marker arguments currently receive located `E_UNSUPPORTED`
diagnostics, including inferred arguments and completed recursive nominal
arguments. Written lifetime-bearing applications and phantom-only covariance
proofs remain explicit boundaries. The frontend does not erase those regions
or claim a stored reference which is absent at runtime. Abstract `T: 'a`
dependencies still apply when a marker is captured into an opaque callable.

The [core facade proof](../tools/core-facade-test.sh) covers exact source queries,
checked edits, declaration-shape invalidation, nominal unit boundaries and the
actual emitted marker types through both production layout calculations.
The conformance cases distinguish non-Copy element types, absent Send/Sync
obligations, whole-value outlives requirements, destruction, region boundaries
and attempts to use the physical array representation as source authority.

### Branded arena handles

Every `std::arena::Arena` value is a brand, and every `Handle<Kind>` belongs to
the arena that issued it. Source checking infers this without annotations,
through function signatures, owning structs, enum payloads, `Option`,
collections, references and returns. `contains`, `get`, `get_mut` and `remove`
assert that the handle belongs to the receiving arena. A handle that provably
comes from another arena of the same Kind is refused with `E_BRAND`, located at
the use or at the call that carries the handle into it:

```rust
let mut graph: Arena<Node, Kind> = Arena::new();
let mut scratch: Arena<Node, Kind> = Arena::new();
let stray = scratch.insert(node);
path_weight(&graph, stray)  // E_BRAND: path_weight uses `stray` with `graph`
```

Each `Arena::new` call, and each call to a function returning a fresh arena
such as `Tree::new`, mints a brand. Data flow merges brands and never fails by
itself, so arenas of one Kind can live side by side, in one `Vec`, in one tuple
or behind one reassigned variable. Each function gets an inferred summary of
which result and written positions share a brand with its inputs and which
input pairs it uses together. If summary inference exhausts its fixpoint budget,
source checking reports `E_BRAND_LIMIT`. To move a handle
between arenas on purpose, write `arena.recognize(handle)`, which returns the
handle under `arena`'s brand when `arena` issued it and `None` otherwise.

The rule is a producer policy over concrete unoptimized lowering, like overflow
at direct calls. It adds no IR type, operation or checker rule. Flows it cannot
follow stay unconstrained and keep the run-time owner check: closures and
`dyn` calls, recursive type positions, handles from two arenas merged into one
variable or collection, iterations of one `Arena::new` site, and bodies across
authenticated unit boundaries. A recursive type position is one reached through a
type on the same cycle, such as the nodes inside `children: Vec<Node>` of `Node`;
the handles `Node` holds directly stay tracked, whatever the field order and
whichever function first mentions the type. Cases: [brand fixtures](../tests/conformance/brand).

## Function specifications

Use [`proof`](proof.md) to check an explicit implication certificate over
one function’s positional snapshots.

Free functions, inherent methods and trait methods may declare preconditions
and postconditions with or without explicit type and lifetime parameters.
[Written lifetimes](../tests/conformance/library_contracts/named_lifetimes.vva) constrain the
origins of views. They add no predicate inputs.

```rust
#[requires(count <= input.len())]
#[requires(input.len() <= 4096usize)]
#[ensures(result.len() == count)]
#[ensures(result.len() <= input.len())]
fn prefix<'a, T>(input: &'a [T], count: usize) -> &'a [T] { &input[..count] }
```

The total fragment contains bool literals, decimal i64 literals (including a
directly signed minimum), decimal literals with the `usize` suffix, bool/i64/usize
parameter names, postcondition `result`, parentheses, `!`, `&&`, `||`,
scalar comparisons, and non-chaining widened `usize` addition/subtraction.
Equality
requires matching scalar kinds or a `usize`/widened mix; ordering requires a
matching i64 pair or unsigned/widened operands. Unsuffixed literals remain i64:
compare a length against
`0usize`, not `0`. Unsigned comparisons preserve the complete 0 through
18446744073709551615 range on both Linux targets. The equivalent 64-bit
`isize`/`u64` representations and type aliases retain their scalar semantics.
Comparisons cannot be chained without parentheses. Decimal leading zeros are
accepted; radix prefixes, digit separators and other suffixes are refused.
A minus may precede only an unsuffixed decimal literal. Every clause produces bool.

`input.len()` observes a named immutable slice or string parameter; `result.len()`
observes an immutable slice or string result in a postcondition. These are
dedicated descriptor observations, with no method lookup or ordinary function
call. Slice lengths count elements, including zero-sized elements; string lengths
count UTF-8 bytes, including embedded zero bytes. Subviews report their own count.
No element contents or owned-container storage are read through those
**view** observations. The separate owned-length observation admits
`Vec<T>` / `String` owners and parameters that lend one, shared or exclusively
([shared loans](../tests/conformance/library_contracts/shared_loan.vva)). For returns
it admits only owned `Vec<T>` and `String`. Other nominal wrappers, arrays,
mutable views, nested references and projected fields are refused. The
canonical String must have the independently checked exact `$std::string::String`
non-Copy, single-`bytes: Vec<u8>` representation. Vec counts elements
(including zero-sized ones), String counts UTF-8 bytes. Neither observation
performs method lookup, reads elements or executes user code.

All parameter reads and lengths denote **entry values**, including after
reassignment. A binding such as `mut input: &[u8]` is permitted: only its entry
length is captured. Snapshots contain scalar words, never references to later
storage. An owned-container parameter is captured once at entry, even if its
exclusive loan changes its length later. In an `ensures` clause only,
`old(v.len())` explicitly names that entry count for an owned-container parameter,
and `result.len()` means return count. Bare `v.len()` also means entry count, but
an `ensures` clause refuses it for a `&mut` parameter, where a reader expects the
length at return: write `old(v.len())`, or return the new length and use `result`.
`old` on a result, view, arbitrary expression, or in a `requires`
clause is refused. A specification `+` or binary `-` accepts exactly two `usize` operands,
including length observations. The result is an exact widened signed count
(two 64-bit limbs): even `18446744073709551615usize + 1usize` is greater
than every `usize`, never wrapped to zero or trapped. The result can be compared
with another widened count or an ordinary `usize`, but cannot enter another
arithmetic operation. A nonnegative unsuffixed decimal literal in the `i64` range next to a
`usize` operand in `+` / binary `-` becomes `usize` (so `old(v.len()) + 1`
works). A bare length comparison still requires a suffixed `usize` literal.
Signed `i64` arithmetic, chained arithmetic, multiplication, division, and
unary minus on anything but a decimal signed literal remain refused. Ordinary
checked arithmetic is unchanged. Result observations describe the value at a
normal return before its
transfer to the caller. `result` cannot also be a parameter name.
Bindings resolve only to unique named parameters, never ordinary locals, constants
or globals. Calls, arithmetic other than the single widened unsigned delta,
indexing, casts, dereferences, blocks and macros are outside the fragment. Invalid expressions and attachments produce a located
`E_CONTRACT`. Inherent methods use the same signature slots, including `self`
only when its resolved type has an admitted scalar or immutable-view shape.
An ordinary method call is no predicate observation.

A clause can read a field of a parameter or of the result: `w.lo`, `self.hi`,
`result.window.lo`.

```rust
struct Window { lo: usize, hi: usize }

#[requires(w.lo <= w.hi)]
#[requires(w.hi <= text.len())]
fn show<'a>(text: &'a [u8], w: &Window) -> &'a [u8] { &text[w.lo..w.hi] }
```

The parameter is a struct taken by value or by shared reference. Every step is
a named field of a struct that is not sealed, and the last one is a bool, i64
or usize. The function must be allowed to name each field, or the clause
produces `E_PRIVACY`. A parameter behind `&mut` is refused: take a shared
reference or the value. A sealed type states such a rule in its
[`Invariant`](#mutable-sealed-invariants) instead. Tuple fields such as `w.0`,
the length of a field, a field behind a second reference, indexing and method
calls stay outside the fragment. A field of a parameter is its entry value, as
every parameter read is, also after the body
[changes its own copy](../tests/fixtures/spec_contracts_fields.vva). A field of
the result is read at a normal return. A clause of a trait method is read
against each implementing type, so `self.lo` needs that field in every
implementation. Behind `dyn` the receiver has no fields and such a clause is
[refused](../tests/fixtures/spec_contracts_refused/field_dyn_self.vva); a field
of a struct parameter is still read.
A selected trait implementation inherits its declaring method's ordered
predicates by signature position, not by parameter spelling. An implementation
may omit either kind or repeat its entire graph exactly; any different explicit
precondition or postcondition is refused, including stronger preconditions and
weaker ensures. No implication is inferred. Static dispatch, borrowed dyn and
owned dyn enforce the declaration's guards at its authored attribute sites.
A dyn descriptor independently commits to the exact graphs at its slots.
Associated constants, const parameters on authored
contract attachments, argument-position impl Trait and generated contracts
remain deferred; authored `cfg_attr` can select a contract.
A type-generic template retains its authored clauses. Both impl-level and
method-level type arguments are substituted before predicate admission. Abstract
definition verification does not assume contract truth. Each demanded instance is
checked against its resolved signature: for example, a scalar observation of
`T` may admit bool, i64 or usize instances and refuse a u8 instance. Undemanded
templates have no checked predicate graph; predicate admission waits for a use.
The contract vocabulary and view shape are unchanged.

Each clause is a finite, well-typed graph of literals, captured scalar/length reads
and total operations. Independent checking proves that predicate evaluation
terminates and has no host operations, guest heap allocation or language traps.
An empty authority ceiling alone does not prove those properties. Finite
implementation storage still uses the ordinary resource checks.

Preconditions execute in declaration order before body instructions.
Postconditions execute in declaration order on every normal return against entry
snapshots and the returned value. A false clause traps at its attribute:
`R0009 precondition failed` or `R0010 postcondition failed`. Body traps,
divergence and process exit do not run postconditions. Enforcement is identical
on both engines and always enabled, including with debug assertions off.
Contracted callees cannot yet be inlined by optimization or source refactoring.

Source admission checks unconditional direct calls in the entry block of each
concrete function. For a precondition consisting of one `==`, `<`, `<=`, `>` or
`>=` comparison of `usize` values and immutable view lengths, the caller must
establish the comparison. The same rule applies at an entry-block return from
a concrete implementation that inherits a trait postcondition. A generated
[trait object method](../tests/conformance/library_contracts/object_forward.vva)
only forwards to that declaration’s slot. The concrete method still has to
[prove the result](../tests/conformance/library_contracts/reject_object_result.vva),
and dynamic calls retain the [runtime guard](../tests/conformance/library_contracts/object_result_trap.vva).
A failed proof reports
`E_CONTRACT` at the call or return and identifies the declaration and comparison.
In a source unit, both locations use the physical files selected by the manifest.

The proof uses literals, fixed array lengths, copies, exclusive-end subview
lengths, field values of locally built structs and tuples, entry preconditions
and postconditions of normally returning direct calls. Checked unsigned addition,
subtraction and division supply order bounds; subtracting a literal also lowers a
literal lower bound by that amount. A strict comparison with a literal equals the
non-strict one offset by one, so `m > 3` establishes `m >= 4` and `m <= 8`
establishes `m < 9`. A mutable loan or drop of a local discards its earlier value
and field values. A field observation is such a field value: it is known from
a struct literal, from an assignment to the field, or from a postcondition of
the call that returned the struct, and a shared reference carries what its
struct was known to hold. After `widen(&mut w)` nothing is known about `w`, so
a following `show(&text, &w)` is
[refused](../tests/fixtures/spec_contracts_refused/field_after_write.vva) with
``cannot prove precondition of `show`: arg1.lo <= arg1.hi``.
Proof stops at the first branch or loop, so an `if` before a
call keeps a call the proof cannot discharge on its runtime guard. Path-dependent
calls and returns, indirect calls, owned-container observations and compound
predicates retain their runtime guards. Source
admission also preserves every guard it has proved.

The checker can also prove an existing `result >= Nusize` on normal returns
whose values all come from immutable literal slots. At a specific direct call,
it can prove `input >= Nusize` from the argument's literal or from a sufficient
proved postcondition on the call that supplied it. Each proof concerns one
checked instance or call site. It assumes neither termination nor successful
execution of a guard. A buffer API can state
that a count fits its input, compare input lengths and bound its returned view,
without arithmetic or reading memory contents. The checker admits a well-formed
false clause; execution then traps. Checked interfaces retain the predicate, and
`query --kind contracts` exposes its checked fragment and runtime enforcement
status. A checked edit can require `contracts-unchanged` to preserve the ordered
precondition and postcondition graphs on every checked instance it selects,
including a method's inherited predicates. Moved guard locations are allowed.
See [checked edits](structure.md#inspecting-function-specifications),
[unit contracts](units.md#function-specifications) and
the [IR representation](ir.md#function-specifications).

[Library contracts](../tests/conformance/library_contracts/) include the
returned view bounds of `std::text::trim` and `std::str::trim_ascii`. For
`Vec::split_off`, `at` must be at most the entry length and the returned
length equals that length minus `at`.
`Duration::from_mins` and `Duration::from_hours` require the converted seconds
to fit in `u64`. An unconditional direct call in the entry block needs a
provable bound even when its argument is a variable.

## Paired calls

`par { f(x), g(y) }` returns the tuple of results in source order. Both arms
must be direct calls. Evaluate the left argument list and then the right
argument list, once each, before starting either call. The reference execution
then calls `f` followed by `g`. A trap in the first arm takes precedence.
Scheduling cannot be observed by the program.

The two argument lists borrow simultaneously. Shared views may overlap.
Exclusive loans must be disjoint. Both `split_at_mut` and `disjoint_mut`
can prove that separation. An owner can move to only one arm and cannot move alongside
a loan of its storage. For example, [two blur rows](../tests/conformance/par/blur.vva)
read one overlapping input and update separate output rows.

Arguments and results can own ordinary scalar and aggregate data, including
vectors and boxes. A top-level input may also borrow such data or a slice or
string, and an input may [store shared views](../tests/conformance/par/stored_views.vva)
at any depth: in fields, collections, trees and closure captures. A [result may store them](../tests/conformance/par/result_views.vva) too
and keeps its inputs borrowed, as after an ordinary call. An exclusive
view crosses only as a direct input. Interior mutable storage,
guards, capabilities and erased values cannot cross the boundary, also not
behind a view. Each arm must have
empty host authority throughout its calls and cleanup. Calls through erased
interfaces, opaque imports and operations that obtain a global arena
incarnation are excluded, even behind a declared empty authority ceiling.

An arm may reach another `par`, including through recursion. In
[merge sort and tree sum](../tests/conformance/par/merge_sort.vva), each
sort borrows its own half until the join, then merges both halves. On
Linux x86-64 a successful launch divides the remaining width between the
two subtrees, counting the caller. A subtree with no spare thread runs in
order. Joining returns its worker budget and allocator state to the caller.
The first trap in left-to-right depth-first order wins among completed
arms. A started sibling must finish before the trap propagates.

For indexed work, `std::slice::par_chunks_mut(&mut items, size, visit)`
calls `visit(start, chunk)` once per nonempty chunk, in increasing order
of the starting element index. The last chunk can be short. Zero size
traps even on empty input. The [library](../library/slice.vva) recursively
divides the number of chunks in half and uses `split_at_mut` at a chunk
boundary. For example, a size of four on nine elements gives starts
0, 4 and 8 with lengths 4, 4 and 1.

`par_map_reduce(&items, size, map, combine)` calls `map(start, chunk)` for the
same chunks and joins the owned results with `combine(left, right)`. It returns
`None` for empty input. The chunks split at half their count and join left
first at every thread count, so the result never depends on threads. `size` is
part of a floating-point result, which can differ from the left fold:
[this f32 sum](../tests/conformance/par/map_reduce.vva) is 0 with two elements
per chunk and 1 in one chunk.

Use `par_chunks_mut_with(&mut items, size, a, b, visit)` to pass two
shared inputs directly. The visitor receives `(start, chunk, a, b)`.
The inputs can be slices or strings. Use `&()` for an unused input.
[Working example](../tests/conformance/par/chunks.vva). The same
rules apply to the visitor and its captures as to any other arm,
even for an empty input. A visitor can also
[capture shared views](../tests/conformance/par/capture_chunks.vva), so
`par_chunks_mut` covers any number of shared inputs.

`std::slice::par_for_each(&mut items, visit)` uses chunks of one element
and passes the index and `&mut T` to the visitor. It supports
[nested and recursive calls](../tests/conformance/par/for_each.vva).

An entry can request scheduling permission through one affine `Threads`
parameter. For `threads: Threads`, pass `--grant threads=N` with a positive
decimal `usize`. With no parameter, an omitted grant or width one, calls
run in order. Width is an upper bound on concurrency for the invocation.
The program cannot read it. The prelude's `threads.run(|| work())` borrows
the token and invokes the closure once. Plain calls in that closure may use
the caller's capabilities. The restrictions above apply at each `par`.
Compare the [recursive log counter](../tests/par/log.vva) with
[chunked counting](../tests/par/log_chunks.vva). The second passes text
and line boundaries to each visitor and writes each map into a separate
slot. [Llama matrix multiplication](../examples/llama/math.vva) passes
two shared slices and splits only the output rows.
[Execution checks](../tools/par-test.sh)

### Scoped tasks

[`std::task::spawn(worker, local)`](../library/task.vva) runs two
`FnOnce` closures in one scope. Put the work to overlap with the worker
in `local`. Both calls have finished when `spawn` returns. The caller gets
a [linear](#linear-values-and-normal-return-obligations) right to the
worker's answer and the local result. Transfer that right or call
`join()` exactly once on each normal path, even for a scalar answer.
Joining retrieves the value without waiting or allocating a thread.

```rust
fn main(threads: Threads) -> usize {
    let batch = vec![20usize, 21];
    let (worker, extra) = std::task::spawn(move || batch[0] + batch[1], || 1usize);
    worker.join() + extra
}
```

The caller is the left arm of a [paired call](#paired-calls), so a
caller trap has priority. The same grants, capture restrictions and
serial fallback apply. Both closures can read a [shared slice](../tests/conformance/task/shared.vva).
A captured exclusive loan, a shared cell or an Rc handle cannot cross.
There is no way to detach a worker or wait on a peer.

#### Joining a batch

[`std::task::spawn_many(jobs, work, local)`](../library/task.vva) runs
one worker for each input in a `Vec<I>` alongside a single caller job.
The shared callback `work(index, input)` implements `Fn(usize, I) -> T`.
It gets the zero-based index and ownership of the input.
The caller runs `local()` once, even for an empty batch. All calls finish
inside the scope, which returns `(Join<Vec<T>>, U)` where `U` is the
caller's result. [Joining](../tests/conformance/task/spawn_many.vva)
returns the worker results in input order. Even an [empty batch](../tests/conformance/task/many_missing.vva)
requires one join or transfer on normal return.

Workers and the caller can read a [shared slice](../tests/conformance/task/many_shared.vva).
Worker results require `T: 'static`, so they cannot retain a
[borrow of that slice](../tests/conformance/task/many_views.vva).
[Paired-call checks](#paired-calls) apply at every batch size. The caller's
trap takes priority, then the lowest worker index. The batch uses one private
slot per input and the same thread budget and serial fallback as `spawn`.

#### Updating a shared value

`std::task::update(&mut state, worker, local, commit)` gives both jobs a
shared view of the same state. After they finish, the owner calls
`commit(&mut state, worker_result, local_result)` once. Neither task
can write through its view. A trap in either task skips the commit.
The programmer chooses how to combine the results.
[Appending two proposals](../tests/conformance/task/update.vva) preserves argument order
at every width. [Rust comparison](../tools/task-witness.sh)

`std::task::try_update_many(&mut state, jobs, propose, commit)` consumes a
`Vec<I>`. Each job calls `propose(index, &state, job) -> Result<P, E>`
once, reading the same state. A returned error leaves the other jobs running.
After they join, the owner selects the error with the lowest zero-based index,
drops every other reply in input order and returns `Err((index, error))`
without changing the state. On success the owner calls
`commit(&mut state, Vec<P>) -> R` once with the proposals in input order
and returns `Ok(result)`. [Empty input](../tests/conformance/task/proposal_batches.vva)
still calls commit. A [proposal trap](../tests/conformance/task/proposal_trap.vva)
prevents commit even after a typed error. A commit that traps can already
have changed the state.

The [paired call](#paired-calls) rules apply to the proposal function and
its inputs and replies at every batch size. Jobs and captures can
[borrow](../tests/conformance/task/proposal_borrow.vva). The three output
types `P`, `E` and `R` require `'static`, so none can borrow the state.
Both kinds of reply must permit destruction. Storage grows linearly
with the number of jobs. The owner decides how to validate and combine
[proposed deltas](../tests/conformance/task/proposals.vva) and can return
[each prefix value](../tests/conformance/task/proposal_counters.vva).

### Ordered message batches

`std::task::phase(inputs, produce)` consumes a `Vec<I>`. For each input
it calls `produce(input, tx)` once with a private `&mut Sender<T>`.
The callback implements `Fn(I, &mut Sender<T>)` and may send zero or
more messages. A send moves its argument into the producer's own buffer.
[Reading a moved vector](../tests/conformance/task/after_send.vva)
or [reading the buffer](../tests/conformance/task/early_receive.vva)
inside the callback is a compile-time error.

```rust
fn main(threads: Threads) -> usize {
    let log = vec![7usize];
    let pair: Vec<usize> = std::task::phase(vec![0usize, 1], |_, tx| tx.send(log[0]));
    pair[0] * 10 + pair[1]
}
```

The returned `Vec<T>` contains the messages in input order, then in
send order for each input. Empty input gives an empty vector. A trap
publishes no batch. All producers join before the caller gets the vector,
so a receiver never waits on a peer. A [cycle](../tests/conformance/task/cycle.vva)
would need a result before it was initialized. To [reply to requests](../tests/conformance/task/request_reply.vva),
pass the returned vector to another phase. Include an identifier in the
message if the receiver needs to know who sent it.

The [implementation](../library/task.vva) gives each producer a disjoint
slot with `par_for_each`. The [paired call](#paired-calls) rules apply
even to a single input. Storage grows with input slots and buffered
messages. Parallel work can read a shared log, but a
[boxed tactic](../tests/conformance/task/boxed_tactic.vva) still requires
erased dispatch. Run it after the phase or use a concrete closure.
[Pipeline](../tests/conformance/task/pipeline.vva) ·
[Fan-out and collection](../tests/conformance/task/fanout.vva) ·
[Empty and uneven batches](../tests/conformance/task/filtered.vva)

### Worker pools

`std::task::Pool::new(states)` gives each position in a vector a worker.
A [round](../tests/conformance/task/pool_cache.vva) lends each worker its
own state and returns the pool after all calls join. The states survive
between rounds. The host may run each call on a different thread or run
them all in order. The [paired call](#paired-calls) rules still apply.

```rust
fn main(threads: Threads) -> usize {
    let mut pool = std::task::Pool::new(vec![1usize, 2]);
    for n in 1..4 {
        pool = pool.round(|_, state| *state += n);
    }
    let states = pool.shutdown();
    states[0] + states[1]
}
```

Each operation takes ownership of the pool. Transfer it or
[shut it down](../tests/conformance/task/shutdown.vva) once on every
normal path. Shutdown returns all states in index order, including an
empty vector for an empty pool. [Missing shutdown](../tests/conformance/task/missing_shutdown.vva)
and [another round after shutdown](../tests/conformance/task/after_shutdown.vva)
are checked errors.

`pool.request(|index, state, version| ...)` returns the pool and one
sealed set of replies. A round, request or stream advances the pool's
`usize` version once, starting at one. Every worker in a request sees
the same version. With `let (pool, answers) = pool.accept(replies);`,
`answers` is `Some(values)` in worker order only for the latest
[request on this pool](../tests/conformance/task/versioned.vva). Otherwise
the payloads are dropped and the owner gets `None`. Worker state changes
remain. Acceptance consumes the replies and leaves the version unchanged.
The checker refuses [direct access](../tests/conformance/task/stale_reply.vva)
and [reuse](../tests/conformance/task/reuse_reply.vva). Freshness is tested
when the owner accepts, with no restriction on later use of accepted values.
Each pool takes a fresh execution-local [arena identity](#branded-arena-handles)
at construction, outside parallel arms. Identity or version exhaustion traps.

For a [stream](../tests/conformance/task/stream.vva), call
`pool.stream(next, receive)`. Each live worker calls `next(index, state)`
once per step. `None` retires it for this stream. After each join the owner
calls `receive(index, message)` for each `Some(message)` in index order,
before any worker can produce again. The stream returns the pool when
all workers retire. It buffers at most one message per worker. A trap in
a producer prevents delivery of that step. Effects of earlier deliveries
remain. A producer that never returns `None` can keep a stream running.

### Bounded inboxes

An owner can buffer messages between calls with
`std::task::Inbox::<T>::new(capacity)`. The capacity counts queued messages.
[Zero](../tests/conformance/task/inbox_zero.vva) traps at construction.
Storage grows as messages arrive under the usual allocation limits. Pending
offers and payload bytes need their own budgets. Each operation borrows the
inbox exclusively and returns without waiting.

* `try_send(message)` returns `TrySend::Sent` after adding the message at
  the back. A [full inbox](../tests/conformance/task/inbox_one.vva) returns
  `TrySend::Full(message)`. After either kind of close it returns
  `TrySend::Closed(message)`, even when full. Both return the original value.
* `poll()` removes the oldest message as `Poll::Item(message)`. With no
  messages it returns `Poll::Empty` while open and `Poll::Closed` thereafter.
* `finish()` stops admission and allows [draining](../tests/conformance/task/inbox_drain.vva).
  `cancel()` also [drops queued messages](../tests/conformance/task/inbox_drops.vva)
  in arrival order, including after a finish. Repeated closes are harmless.
  Messages must be droppable and [borrowed data](../tests/conformance/task/inbox_borrowed.vva)
  must remain live through its use.

The caller chooses which producer to serve and when to retry. For example,
[this pool owner](../tests/conformance/task/inbox_pool.vva) accepts only current
replies, keeps one pending offer per worker and alternates priority. A driver
can [detect a stuck exchange](../tests/conformance/task/inbox_pipes.vva)
without blocking a worker. The inbox provides no shared endpoint or automatic
disconnect. The owner closes it explicitly.

## Suspended functions

A function that takes its operations as `ops: &mut C`, with one trait bound on
`C`, can also run in turns. `suspend f(_, args)` runs `f` up to its first call
of an operation and returns a turn. Nothing about `f` changes, and a direct
call with a value that implements the trait still works.

```rust
trait Ask { fn number(&mut self, n: i32) -> i32; }
fn add<A: Ask>(ops: &mut A, start: i32) -> i32 { let a = ops.number(start); a + 1 }

fn main() -> i32 {
    let mut turn = suspend add(_, 5);
    loop {
        turn = match turn {
            Ask::number(n, k) => k.resume(n + 1),
            Done(value) => return value,
        };
    }
}
```

| Form | Meaning |
|---|---|
| `suspend f(_, args)` | start `f`; the arguments are evaluated and moved or borrowed as in a call |
| `suspend f` | the type of its turns, for fields, signatures and containers |
| `suspend Trait -> R` | the common type of the turns with these operations and this result |
| `suspend f<'a, T>` | the same with its region and the type arguments of `f`, without the operations type |
| `Trait::op(args, k)` | a turn that waits for the reply to one operation |
| `k.resume(reply)` | go on to the next turn; this consumes `k` |
| `Done(value)` | a turn whose function has returned |

A turn is an ordinary owned value. It can wait in a
[queue inside a struct](../tests/conformance/suspend/interleave.vva), and
[two uploads](../tests/conformance/suspend/uploads.vva) can share one thread
while each is written as straight-line code. Dropping a turn or its `k` cancels
the function there: its live locals are dropped in the same order as when it
[returns at that point](../tests/conformance/suspend/cancel.vva). A turn that
holds a [linear value](#linear-values-and-normal-return-obligations) cannot be
dropped, so its function has to be resumed until it settles the value.

A turn borrows what its arguments borrow, for as long as it or a view from one
of its requests lives. All regions of `f` become the one region of the turn. A
local cannot stay borrowed across a request, and a request cannot carry a view
of a local, because the local moves into the continuation. Read an owned value
or an index again after the reply instead. A value that was moved in part or on
only some paths must be moved or dropped completely before the next request. A
request can carry an [exclusive view](../tests/conformance/suspend/exclusive_request.vva)
of an argument if the function does not use that argument again. If the
function never calls an operation that takes an exclusive view, match that view
[with `_`](../tests/conformance/suspend/exclusive_uncalled.vva). When `f` has
several exclusive arguments of one type and passes one of them to an operation,
its turns can be refused, above all in a loop. A lifetime that `f` or an
operation leaves out, as in `&Cue` for `Cue<'_>`, is the region of the turn
([cases](../tests/conformance/suspend/unwritten_lifetime.vva)). A reply cannot
leave one out, because it would borrow the operations.

A [recursive parser](../tests/conformance/suspend/parser.vva) can ask for one
token at a time, even when the next token determines how deep it will go.
A direct call to the same instance of `f` saves its return site and live
scalars on a private `Vec`. A return restores the last caller. Only a return
with no caller left produces `Done`. A request moves the vector into the
continuation, so dropping it cancels all the callers too. Suspended recursion
can exhaust the heap (R0006 at the push). Ordinary calls still use the
[call stack](#stack-ceiling).

Apart from the operations, the parameters, result, request arguments, replies
and values kept across a recursive call or request must be scalars (including
`()`). [Keeping a loan](../tests/conformance/suspend/recursive_loan.vva) across
the call is refused. [Copy the scalar](../tests/conformance/suspend/recursive_scalar.vva)
before the call instead. The private frame has no `Clone`, comparison or
`Hash` implementation.

`f` can pass its operations on to [helpers](../tests/conformance/suspend/helpers.vva),
which take them as `f` does, in any argument position. A helper becomes part of
the body of `f`, so its requests are requests of `f`, and a local that `f` lends
to it with `&` or `&mut` can wait in the continuation with everything else. A
function that reaches itself through a helper
[is refused](../tests/conformance/suspend/helper_recursive.vva), and so is a
helper with a contract. A `String` lent as `&str`
[can wait too](../tests/conformance/suspend/helper_text.vva). A helper cannot
hold a slice range, or another view that it was not lent as a plain `&place` or
`&mut place` of a local, across a request. The operations cannot be stored.

`suspend Trait -> R` is [one type](../tests/conformance/suspend/common.vva) for
the turns of all functions that the program suspends with these operations and
this result, for example in `Vec<suspend Ask -> i32>`. A turn of one function
becomes a common turn where that type is expected. Write the trait's type
arguments, and its region if the turns borrow, as in
`suspend Io<'a, u8> -> usize`. Functions with type parameters of their own are
not part of it, and a turn inside a tuple does not become a common one. If
[one of the functions](../tests/conformance/suspend/common_exclusive.vva) holds
an exclusive view, the common turn does too, and cannot wait in a `Vec`. If a
request also carries an exclusive view, a loop over common turns can be refused.

A turn is `Clone`, `PartialEq`, `Eq` or `Hash` when everything it can hold is,
so a program can [try each reply on a copy](../tests/conformance/suspend/copied.vva)
and skip states it has seen. Equal turns wait at the same request with equal
locals. A plain value that is no longer needed does not count, but one that is
still to be dropped, such as a `String`, does. A copy clones what the
turn holds and runs on by itself. A turn that holds
[an owner without `Clone`](../tests/conformance/suspend/copied_owner.vva)
cannot be copied, nor can the turns of a function that takes
[an exclusive view](../tests/conformance/suspend/copied_exclusive.vva).
What counts is every request of `f`, not only the one at which it waits, and
what every operation of the trait carries, also one that `f` never calls. In a
generic function or a method, every argument of `f` counts too.

`f` cannot hold a turn of itself, nor
[a common turn](../tests/conformance/suspend/common_holds_itself.vva) that could
be one. `f` must be a free
function without contracts. Its trait has at least one operation and can have type parameters but no
supertraits, associated items or generic operations, and a reply cannot borrow
from the receiver or the arguments. A declared item named `Done` in scope keeps
its own meaning. A program that uses `suspend` is elaborated in full after each
edit. [Examples and refusals](../tests/conformance/suspend/)

### What one fact changed

`std::turn::interfere(plus, minus)` runs two turns to their end and cancels equal
requests in pairs. What is left is what the two runs do differently:

```rust
let had = App { clicked: None, ..app };
for (asked, sign) in std::turn::interfere(suspend draw(_, &app), suspend draw(_, &had)) {
    if sign < 0 { continue; }
    match asked { Host::fill(b, c, _) => screen.fill(b, c), Host::send(w, _) => screen.send(w), Done(_) => {} }
}
```

`draw` draws every button. Only the one that was clicked reaches the screen.
The result is a `Vec` of each request with its sign, 1 for `plus` and -1 for
`minus`, in the order in which they were made. The two runs take turns, `plus`
first. A request is matched like a turn, with `()` in place of `k`. It is never
`Done`, but the `match` still needs that arm or `_`.

Neither run can reach a host: `interfere` carries out nothing, and the caller
decides what a request that only `minus` made should mean. Every operation of
the trait and the function itself must return `()`, written so or left out,
because nobody is there to answer and a result would be lost. Anything else is
`E_TRAIT`, as are requests without `PartialEq`. A run may
[hold a `&mut` view](../tests/conformance/library_turn/exclusive.vva), if each has its own. Both turns have one type. For two
functions, give both the [common type](../tests/conformance/library_turn/two_functions.vva)
`suspend Trait -> ()`. Equal requests far apart are found by a search through
everything not yet cancelled, so two long runs with little in common take
quadratic time, and both runs still do all their own work.

`std::turn::Turn` is the trait behind it, for functions that take
[any such turn](../tests/conformance/library_turn/any_turn.vva). `turn.step()`
gives the request and the next turn, or `None` at the end. The module is loaded
only for programs that write `std::turn` or `turn::`.
[Example](../examples/difference.vva) · [Cases](../tests/conformance/library_turn/)

## Changes nobody may notice

A type can hold more than it says: the paths of a union-find, the order of a
bag, the common factor of a fraction. `#[unnoticed_by(..)]` on the function that
makes such a change lists the functions that must answer the same before and
after it, and the compiler writes the test.

```rust
#[valid(is_forest)]
struct Sets { parent: Vec<Cell<usize>> }

#[asked_when(a < s.parent.len() && b < s.parent.len())]
fn same(s: &Sets, a: usize, b: usize) -> bool { find(s, a) == find(s, b) }

#[unnoticed_by(same, find, peek when x < s.parent.len())]
fn compress(s: &Sets, x: usize) { find(s, x); }
```

`valvalia test` then draws values, applies up to six moves to a copy, and asks
the question about both:

```text
native: same / compress: not noticed in 2000 trials (seed 1224)
  2000 trials: the moves changed the value in 1468, same was true before them in 1543
  78632 draws: 60118 thrown away by valid, 16039 by asked_when, 475 without an allowed move
```

`peek` reads one parent, so it does notice, and its test fails with the smallest
case found: `s = Sets { parent: [0, 0, 1] }; compress(s, 2); .. peek(s, 2): 1
before, 0 after`.

| Attribute | On | Meaning |
|---|---|---|
| `#[unnoticed_by(f, g when COND, h)]` | the move | `f`, `g` and `h` may not notice it. A condition covers the names before it, back to the previous condition: here `f` and `g`, not `h`. It reads the move's parameters and says when the move is allowed |
| `#[asked_when(COND)]` | the question | which arguments it accepts |
| `#[valid(p)]` | the struct | `p(&T) -> bool` says which values count |

Conditions are ordinary Boolean code that the test runs. A question listed by
several moves gets one test that mixes them.

**This is a search, never a proof.** Vectors have at most 7 elements, `usize` is
0 to 7 and `i64` is -6 to 6, so a fault that needs a larger value stays hidden: a
fraction scaled far enough overflows, and no trial gets there. Read the counts. A
move that changes nothing passes every question, and a question that was hardly
ever true was hardly tested. If 100,000 draws do not give 2,000 trials the test
fails, and the type needs a wider `#[valid]`. The seed is fixed, so a run repeats
exactly. "Smallest" is what the shrinker found.

A trap inside a trial (an index, an overflow, a `panic!`) ends the program,
because nothing unwinds. The runner then repeats the same search with every case
written down before it runs, and reports the draw, its seed and the case next to
the trap's own location. That case is not made smaller. A trial that never ends
is not a trap: the test hangs, as any other test would.

The interpreter needs milliseconds per draw, so it stops after 1,000 draws and
reports how many trials that gave.

The move and its questions are free functions of the module that declares the
struct. The struct has named fields of `usize`, `i64`, `bool`, `Vec` and `Cell`,
other parameters are `usize`, `i64` or `bool`, and a question takes `&T` at least
once. Methods, generic items, tuple structs, nested structs, enums and macro output are
refused with `E_UNNOTICED`. The tests are ordinary checked functions over the
library module `std::unnoticed`, which only a program that spells the attribute
loads. The checker and the IR know nothing about them.
[Examples](../tests/unnoticed/) · [refusals](../tests/conformance/unnoticed/)

### Clients that make several calls

An operation that returns nothing can change what the next call sees.
In [this union-find](../tests/unnoticed/words.vva), compressing the path from
vertex 2 in `[0, 0, 1]` preserves every connectivity answer. A client can
detach vertex 1 and then ask whether 0 and 2 are connected. The reply changes
from false to true.

```rust
fn detach(s: &Sets, x: usize) { s.parent[x].set(x); }
#[unnoticed_by(words(2) of same, detach)]
fn compress(s: &Sets, x: usize) { find(s, x); }
```

Both `words(k)` and `callers(k)` search clients of length 1 through `k`,
shortest first. Use a positive decimal length and one list per move. An
optional trailing `when` guards the single move. Each operation takes one
`&T` first, then its own scalar arguments. At each step `#[asked_when]`
determines whether the call is allowed on the current receiver. An absent
guard allows every call. Conditions should only observe their inputs.

- `words(k)` skips a call denied on either receiver and all its continuations.
  Only differing replies count as a notice.
- `callers(k)` skips a call denied on the original receiver. If the changed
  receiver alone denies the call, the client notices the loss before either
  operation body runs. When both allow it, both operations run and differing
  replies count as usual. A call that returns `()` can still lose permission
  or change what the next call sees.

For example, `#[unnoticed_by(callers(2) of arm, take)]` catches a
[tighter limit](../tests/unnoticed/callers-loss.vva). After `arm()`,
`take(1)` still works but `take(2)` loses permission.
[Widening the limit](../tests/unnoticed/callers-widen.vva) passes this search.

The search finishes the first distinguishing length, counts each starting
edit once and prints the first client as a `#[test]`. Run it in the same
module with `#[unnoticed_by]` removed. For a lost call, the test replays the
shared prefix and checks the guard on both receivers with the same arguments.

Both engines enumerate the same small domains. At width `n`, every vector
has length `n` and each `usize` ranges independently over `0..n`. The search
tries widths 1 through 4, or just 4 for structs without vectors. It tries
both Booleans and `i64` from −6 through 6. `#[valid]` filters initial states.
For each length the trial count covers complete clients examined, including
a final lost call in `callers`. Once one client has been examined, the search
skips suffixes on identical field values. It assumes deterministic operations
whose only state is the receiver.
An empty search or the limit of 500,000 attempted inputs and calls gives
too few trials unless a client already distinguished the values. A passing
search makes no claim about other inputs, operations or longer clients.

## Declared authority ceilings

A function can bound the host operations that it and every callee may reach:

```rust
#[authority()]
fn answer() -> i64 { let mut values = vec![40i64]; values.push(2i64); values[0] + values[1] }

#[authority(stdout_write)]
fn announce(out: &mut Stdout) { let _ = out.write(b"ready\n"); }
```

The set is an upper bound, not a required operation list. An absent attribute is
unbounded; an empty set permits allocation, mutation, traps and nontermination
but no host operation. Names use the checked operation vocabulary, including
owned cleanup such as `file_close`. Order and repeated names do not change the set.
The checker includes every local IR operation, even unreachable text, transitive
calls, recursive cycles and structural/custom destruction. A call consumes the
callee's declared set when present, or its derived set otherwise. Thus a caller
must allow the entire callee contract even if the current callee body uses less;
changing that body within its contract preserves the caller's host summary.
The function's own body-derived set must fit its declaration. A generic declaration
holds for each monomorphic instance in the program; refusal names that instance.

Free and block functions, inherent and trait implementation methods, and trait
required/default methods accept the attribute. Other items, fields, inner
attributes and repeated authority attributes refuse. Selected `cfg_attr` payloads use the same
rule. `E_AUTHORITY` locates an unknown name at its token, or an exceeded bound at its
attribute, with the first forbidden operation and one finite call path. Independent
units export the declared host set after proving body containment, so an in-ceiling
host edit can preserve their interface identity and caller reuse. Unbounded
functions retain derived summaries; non-host computation facts still affect unit
identity. [Unit contracts](units.md#what-an-interface-proves)
A path may end at a callee's declared ceiling even when its body uses no host
operation. Trait-selected direct and generic calls consume the trait's declared
promise, even if the concrete implementation declares a narrower one. Ordinary
checked forwarding adapters preserve this selection after specialization. Raw
implementation declarations remain separate facts. An implementation without
its own declaration must still fit any trait promise; an absent static trait
promise retains unbounded static behavior. Unused implementations/defaults and
actual generic instances are checked. Rigid generic verification consumes a
declared abstract trait promise and refuses an unknown abstract trait obligation
under a bounded root; a trap stub is never evidence that that method is empty.
`query --kind authority` reports `declared-bound` beside conservative
`reachable-effects`. Bound presence and set are checked meaning; source position is
metadata. A checked edit that exceeds any bound publishes no source or writer
state. Module ceilings and effect-polymorphic bounds remain separate work.

### Shared erased callable signatures

A shared closure or named function item reference can be coerced when a borrowed
callable type is expected:

```rust
#[authority(stdout_write)]
fn consume(call: &fn[stdout_write](&mut Stdout) -> i64, out: &mut Stdout) -> i64 {
    call(out)
}
```

A bare `fn(A) -> B` cannot be stored by value in a
[field](../tests/conformance/closure_values/reject_callback_field.vva) or passed to a
[function](../tests/conformance/closure_values/reject_callback_argument.vva) or
[trait method](../tests/conformance/closure_values/reject_callback_method.vva).
For a shared callback, [borrow `&dyn Fn(A) -> B` and pass `&f`](../tests/conformance/closure_values/borrowed_callback.vva).
In a struct, name the borrow's lifetime, as in `f: &'a dyn Fn(A) -> B`.
A parameter can also take a named function or closure directly with `impl Fn(A) -> B`.
For an explicit operation list use a borrowed function type as in `consume` above.

The operation list attaches to the function type. `&fn(Args) -> Result` and
`&fn[](Args) -> Result` both promise no host operations; names canonicalize
with the same vocabulary as function attributes. The target's effective contract
must fit that promise even when the descriptor is never invoked. Calls charge
the complete advertised set, so a smaller current target body does not narrow
caller facts. Distinct erased contracts require exact type agreement; this
slice introduces no erased-contract subtyping.

The callable environment stays borrowed and must outlive every use. Only shared
callable environments coerce; mutable/once environments and mutable erased references retain
explicit refusals. Arguments are sized and results are owned, sized values
without views. A function may return the borrowed descriptor under its ordinary
input-derived loan contract. Generic `Fn`, `FnMut` and `FnOnce` uses remain
monomorphized and retain their existing acceptance.

Dyn slots follow the same effective-target subset rule. A `DynCall` consumes
its selected method promise; `Box<dyn Trait>` cleanup consumes the separately
declared drop promise. Both work from authenticated imported interfaces without
requiring the producer's private bodies or a local set of concrete witnesses.

## Checked IR and execution

IR has explicit types, signatures, locals, places, copy/move/borrow/drop and
structured control. Every type/signature/operation shape checks, including dead
code; source inference/trait search never occurs below admission.
Native emission accepts only private CheckedProgram or CheckedUnit proofs;
optimizer output must be rechecked. [Explicit source units](units.md) check one
unit against authenticated dependency interfaces and stream their native linkage.
Their manifest names define source namespaces; ordinary builds retain their
existing single-root behavior. A client can require a total source model of a
finite owner's transitions. Publication checks the selected operations against
the provider's private relation. [Finite transition laws](units.md#finite-transition-laws)
See [IR rules](ir.md) for exact provenance, tag, join, destruction and loop contracts,
and [executable scalar IR](../tests/reference/scalar.vvair) for the primitive prefix.

Strict drop requires initialized storage; drop-if skips an absent exact owned place
but still requires initialized ancestors. Neither moves/drops through a reference
or indexed collection; use checked replace and destroy its separate result.
Conditional cleanup stays at lexical destruction/replacement, never branch joins.
Live owners and reference holders must agree at loop backedges. A plain shared
view local or field can retain a choice of origins across iterations, as in
[selecting the longest word](../tests/conformance/loan_ancestry/header_word.vva).
Every possible owner stays borrowed. The checker revisits earlier accesses
when another origin is added, so [a write before the assignment](../tests/conformance/loan_ancestry/header_write.vva)
can conflict on the next iteration. A shared cursor may
[walk an owned list](../tests/conformance/loan_ancestry/loop_list_walk.vva); the
whole list stays borrowed. An exclusive cursor may walk the same way to
[update](../tests/conformance/loan_ancestry/cursor_update.vva),
[append](../tests/conformance/loan_ancestry/cursor_append.vva),
[remove](../tests/conformance/loan_ancestry/cursor_remove.vva) or
[insert](../tests/conformance/loan_ancestry/cursor_tree.vva) nodes. While it lives,
neither the owner nor a view of a node it passed can be used.
Definite initialization intersects
at branches while possible owners/holes/loans union; reads need definite presence
and every possible holder participates in borrow checks. Safe descriptor-only
storage may end before descendants referring to external owners, never before
actual loans into that storage. One pass over each lowered body places
these early ends (`src/elaborate/loan_ends.vva`); the IR check judges them like any other drop.
A reference that every arm of an `if` or `match` borrowed a joined view through ends once, after
the arms, so the view descends from one ended loan. No reference ends between a tag test and
its branch: the [residual report](ir.md#residual-instruction-report) proves the last arm unreachable from
consecutive tests of one place.
Exact storage identity remains separate from a conservative lifetime/alias footprint.

The backend emits static Linux ELF for x86-64 or [AArch64](native-targets.md).
The [macOS arm64 target](macos-arm64.md) emits a relocatable Mach-O
object for programs using a subset of the system capabilities.
The [UEFI and child targets](uefi.md) admit subsets of the same checked language.
Encoding is separate. x86-64 calls and branches use rel32. AArch64 calls
use page-relative addresses and branches use signed 26-bit word offsets.
An unrepresentable displacement gives a located error.
Scalars use registers or natural-width frame storage; structs/tuples/arrays/enum
payloads and collection elements are inline. Vec is address/length/capacity; Box
and sized references are addresses; slice/text views are address/count pairs.
Aggregate calls/results use frame storage and caller-provided result storage.
Conditional cleanup uses compiler-owned initialization flags, never IR-supplied bits.

Stack addresses remain stable and each stack ends at a [fixed ceiling](#stack-ceiling).
Stack reservation retries smaller extents. On Linux, heap pressure returns
unused stack reservation and later calls regrow pages. On macOS, the accepted
stack mapping stays fixed. Small and medium allocations reuse size classes
in grown regions. Large allocations use dedicated mappings. Linux can remap
them. The macOS runtime copies the live prefix before releasing an old mapping.
Neither allocator nor stack reads RAM/rlimits to plan capacity. Exhaustion is
R0006 (allocation) or R0008 (stack), with located diagnostics.
Bounds, arithmetic, division/shift, UTF-8 and active-tag checks remain.
Locations materialize on cold failure paths; checked-operation lines stay exact,
while allocation/stack failures may name runtime/function locations.
Sealed checked-source runtime alone gets raw load/store/copy/map/unmap/remap.

The independent interpreter uses its own typed heap, initialization/loan identities
and call/control/drop stacks, checking actual references/tags independently.
M_* indicates interpreter safety failure; R* indicates a program trap.

### Size limits

`check` refuses a type whose size does not fit the 64-bit address space (E_TYPE), also
when the program only refers to the type. Two smaller limits belong to the native
backend, so `check` and the interpreter accept the program and `build` refuses it with a
located E_EMIT: the frame of one function, and the offset of a field that an instruction
addresses, must stay below 2 GiB. Keep such data in a `Vec`.

The interpreter keeps one cell for each element of an array or `Vec`, also for elements
without size. `[(); 1099511627776]` costs nothing in native code. The interpreter fills
memory with its cells until the host refuses more, and then traps with R0006.

### Stack ceiling

A call that would take a stack past 256 MiB (268435456 bytes) traps with R0008 at
the called function. Endless recursion therefore stops after about that much
memory, on any machine. Memory below the ceiling is used only when calls reach it.

A program that needs deeper recursion says so when it is built or run:

```sh
valvalia build deep.vva --stack-bytes 4294967296 -o deep
valvalia run deep.vva --stack-bytes 4294967296
```

`--stack-bytes N` takes a multiple of 4096 from 65536 to 70368744177664. It applies
to `build`, `build-entries`, `build-units`, `build-child`, `run` and `test`, and a
built executable keeps its value. Environment variables, resource limits and
host memory never change the ceiling. If the host refuses memory first, R0008
comes earlier.

The compiler is built with 4 GiB because its recursion follows source nesting.

Each thread has its own stack with the same ceiling, so both arms of a `par` may
use all of it. With `--grant threads=N` the stacks together can reach N times
the ceiling. Each arm reserves that address space when it starts. Under an
address-space limit (`ulimit -v`) below N ceilings, build with a smaller
`--stack-bytes`, or late arms get short stacks and may trap early. A child image keeps the ceiling it was built with. UEFI images have
[fixed stacks](uefi.md).

The interpreter applies the same number to its own call stack and traps with the
same code, message and line. It counts 32 bytes for each active call, each local and
each value stored inline in a waiting caller's locals, such as an array element.
An enum counts its current variant, but in an array each element counts as the
largest. Its depth therefore differs from native code: a program near the ceiling can
trap on one engine and finish on the other. Its real memory use is several times the
counted bytes. It checks at calls only, so one large frame that calls nothing
never traps there. Recursion that passes a mutable reference or a trait object down
gets slower with depth and may take very long to reach the ceiling.

## Commands and diagnostics

One static executable embeds frontend, checker, backend, interpreter, CLI and source
library/runtime. sh tools/bootstrap.sh uses the stored seed and verifies byte-for-byte
reproduction without Rust or Node. The optional witness lives under witness/.

| Command | Result |
| --- | --- |
| valvalia check PATH | Source/.vvair check; silent success or located diagnostics. |
| valvalia ir PATH [-o FILE] | Checked textual IR, to stdout unless an output file is supplied. |
| valvalia build-child SOURCE --entry NAME --image-key KEY -o IMAGE; valvalia image-authority IMAGE --image-key KEY | Checked transfer-only image and authenticated canonical authority; verification retains a sealed executable File. See [child image ABI](child-image.md). |
| valvalia build PATH [-o FILE]; valvalia build-entries SOURCE -o DIR --artifact NAME=ENTRY ... | Static executable(s); build defaults to PATH.elf and preserves an existing destination on rejection. Multi-entry checks one source/runtime snapshot and every entry/grant before publishing each NAME and its matched NAME.authority report. |
| valvalia run PATH [--entry NAME] | Execute main, else probe, with native default or --engine interpreter. |
| valvalia test PATH | Discover expectation cases or execute #[test]/IR test functions across native/interpreter routes; details on failure. A program directory runs its CASES, or the #[test] functions of its SOURCE when CASES is empty. Finding nothing to run is an error (E_TEST). Tests written by [`#[unnoticed_by]`](#changes-nobody-may-notice) also report when they pass. |
| valvalia authority PATH | Entry grants and conservative checked operations, calls and owned cleanup. A directory accepts [--format json-v1](#directory-authority-reports). |
| valvalia delta | Frequent accepted rewrites for a writer who knows Rust; ordered from retained diagnostic cases. |
| valvalia build PATH --profile [--profile-ir IR]; valvalia profile FILE [--copy-sites --profile-ir IR --limit N --bytes B] | Sample CPU instruction/frame addresses to OUTPUT.samples.PID; optionally retain exact selected native IR. The default function/kind summary remains at most 40 lines. Explicit copy-site detail requires the matching companion and positive row/byte bounds; see [profile contract](ir.md#native-cpu-profiles-and-selected-ir). |

Program arguments after -- remain exact bytes; compiler arguments require UTF-8.
With `run`, the driver prints integer decimal, bool text, UTF-8 char (including NUL), or
f32:0x plus 8 or f64:0x plus 16 lowercase hex digits and a newline. Unit adds nothing.
A standalone program has no automatic output for a scalar return value.
On native `run`, the driver reads the value through a private descriptor.
It reads 16 bytes for 128-bit integers and 8 bytes for other scalar results.
Private traps carry exact source and message identities. Machine observations
retain the complete text for comparison and authenticated reuse.
User trap records are one bounded `PATH:LINE: RCODE message` line (at most 2048 bytes), with controls/backslashes escaped and overlong paths/messages marked `...`; native failure reporting uses preallocated storage and one complete write, retrying EINTR/short writes.
Standalone failures exit 1. They use granted Stderr (or World) when available
and fall back to granted Stdout. Without either grant they are silent. Run and
test supervisors keep a private result channel and their own output authority.
The driver formats native and interpreted scalar results identically.

--stats reports phase milliseconds, IR/code counts and peak RSS; stored builds append [authenticated-store byte/timing attribution](../bench/compiler-cache-io.protocol.md). --source-dir grants
the source root; --library-dir/--runtime-source replace embedded components explicitly.
--help gives options. Test expectation headers declare value, output bytes, diagnostic
or trap; pending headers name the missing intended feature. The gate compares exact
values/bytes/status/file effects and trap kinds; R0004 expectations classify custom traps, while same-source native/interpreter comparisons preserve their full code, message and location. Exhaustion locations may differ.
Terminating cases use generous watchdogs, mutants a separate short allowance.

Parser recovery synchronizes balanced item/method/statement boundaries, marking
skipped regions E_BLOCKED. Recovered source never authorizes emission. With valid
shared signatures, independent inference/IR body errors accumulate; each failing
body stops at its diagnostic. Diagnostic-only placeholders preserve known signatures
for dependent checks, never executable authority. Shared resolution/signature errors
block dependent work; no fabricated types or ownership facts continue analysis.
Single-error APIs select the first diagnostic from these same production paths. When a rewrite is available, stderr adds VALVALIA_EDITS followed by one JSON object {version:1,path,code,edits:[{start,end,replacement}]}; edits use half-open UTF-8 byte offsets in the unchanged input named by path. Apply each nonoverlapping set atomically, then check the rewritten source again; display line/column values are not edit offsets.

### Directory authority reports

For a reviewed program directory, use `authority DIR --format json-v1`.
This example compares two successful reads of the same program. Change the
manifest between invocations to inspect a proposed grant.

```sh
set -e
program="$PWD/examples/site"
target/valvalia authority "$program" --format json-v1 > before.json
target/valvalia authority "$program" --format json-v1 > after.json
python3 -I tools/authority_changes.py before.json after.json
```

Success writes one UTF-8 JSON object after entry and image admission.
Diagnostics and `--stats` go to stderr. Require exit zero, a complete object
with `schema` equal to `valvalia-authority` and integer `version` equal to 1.
Reject duplicate keys or slots, missing fields, unknown versions and truncated
output. Human wording and JSON key order have no role in comparison.

- `entry` records the manifest path, source, selected name, checked function
  number, `full_world` and ordered `parameters` with slot, name and kind.
  A sole World has one implicit binding. A parameterless entry has none.
- `bindings` follows parameter order. Each row repeats the slot, name and kind.
  `configured` is the exact decoded grant string. Its `origin` names the
  manifest path, zero-based GRANTS index and one-based literal line.
  An implicit World or default Threads width has a null string and origin kind
  `implicit` or `default`. The admitted `selector.kind` is `world`, `none`,
  `absolute_path`, `relative_path` (base and joined path), `environment`
  (variable name only), `ipv4` (address and numeric port), `tcp_port`,
  `threads` (width) or `image` (path and admitted manifest and ELF hashes).
- `checked.closure_sha256` covers the diagnostic-inclusive projected IR after
  the named `domain` and a zero byte. It excludes configured grants.
  `checked.functions` groups reachable operation sites by function. Each
  operation records its kind, structural cleanup flag, instruction index
  and diagnostic source (null if unavailable), line and column. Each checked
  instruction contributes each possible effect once. Indirect promises
  and cleanup count even when execution never reaches them. Function numbers,
  display names and sites can change between compilations.
- `inputs` records the executable and manifest SHA-256, configuration,
  source root and observed external reads. A null SHA-256 records an absent
  candidate. The executable covers the embedded library. `reads_sha256`
  hashes the ordered read count followed by each root, path and lowercase
  digest (empty for absent). Counts and UTF-8 byte lengths use little-endian
  u64. A relative root omits the working directory and makes `complete` false.
  Query afresh when input evidence is incomplete. Keep reviewed inputs
  immutable through build. These observations establish no live handle identity.

With `--store`, a grant edit can reuse the front-end definitions of the
same source and configuration. The compiler independently checks the IR
again, validates the current grants and renders a fresh report. Executable
cache keys continue to include the configured grants.

The [comparison example](../tools/authority_changes.py) reports each changed
entry field, parameter, binding, operation count by kind and cleanup, checked
closure and input field separately. A binding change includes both origins.
A changed closure alone proves no specific behavioral change. Reapply policy
to every binding, including when the operations and closure stay identical.

### Interpreter capability traces

`run PATH --engine interpreter --record TRACE` executes with the supplied
grants and arguments. It creates a new private file (0600 subject to umask).
Keep the trace outside program directories. It can contain file contents,
environment values, arguments, image bytes and entropy. Only replay traces
you trust. SHA-256 detects damage, and anyone who can replace the file can
also replace the digest. A failed recording may leave an incomplete file.
`--input-bytes` also bounds each trace including its digest.

`run PATH --engine interpreter --replay TRACE` takes no command-line grants,
image key or program arguments. Source loading and checking still run.
The interpreter gets recorded results and logical handle numbers. No live
program host is constructed. The driver delivers the matching stdout, stderr
and exit status after successful replay. These options apply to checked Linux
runs with a single program image, without `--stats` or `--unit-provider`.

Call zero compares the entry name and ordered capability names and kinds,
including unused grants. This matters for changes that add authority without
changing any executed operation. Each subsequent request must match in order,
including write bytes, handle identities and read capacities. A final event
compares status, scalar output and diagnostics and must end the trace.
`E_TRACE` reports the first differing call. A different checked program can
pass for this particular input. The [history cases](../tests/change-rules/history/README.md)
exercise both preserved behavior and an intentional reply change.

The binary format starts with `valvalia-trace 2` and a newline, followed by
the recording program's exact checked IR identity (64 lowercase hex bytes),
frames and a 32-byte SHA-256 digest of all preceding bytes. Regenerate older
traces. [Certificate replay](structure.md#certificate-replay) checks this
identity against its parent. Ordinary replay compares calls across programs.
A frame contains
the method name, operands, failure operation, typed response and output buffer.
Numbers and lengths use eight little-endian bytes. This records one interpreter
host boundary. It gives no evidence for native runs, other schedules, child
output written independently of that boundary, or crash recovery.

### Item diagnostics after a source refusal

A source refusal remains authoritative: the command fails and publishes no
checked IR, executable or execution authority. `check` prints the refusal alone.
`check --items` adds `VALVALIA_ITEMS` followed by a schema-1 JSON report of
independent function checks, and an `E_BLOCKED` line for each implementation
header that keeps an item from being checked. The report types each function
again without the refused source, so it takes longer than the refusal. This report cannot replace the ordinary successful source check. Fully
valid inputs retain their existing checking and output behavior.

The report inventories retained non-library function definitions with bodies.
Definitions outside the supported population remain visible as blocked items.
An item ID is the exact loaded source path followed by `@LINE:COLUMN`. When
multiple retained function definitions share that anchor, each receives
`#item=N`, where N is its zero-based ordinal among definitions at that anchor
in retained function order (expansion order for generated siblings at that
anchor). Bodyless declarations participate in that order, although they do not
produce report rows. Macro-generated siblings use their
invocation anchor. Default/Debug methods use their declaration anchor; Hash
methods use the requesting derive attribute anchor. Adding a sibling at an
existing declaration anchor would change a previously unique ID into a suffixed
sibling ID; the separate attribute anchor preserves existing ordinary sibling
IDs. Macro-produced attributes still carry their invocation anchor and use the
same local sibling-ordinal rule. Different
non-library mounts of one path share the same ordinal space, keeping every
reported ID distinct. Standard-library definitions occupy a separate namespace,
even when the library and a user root mount the same path; library definitions
and library dependency IDs are not emitted in this report.

Adding or removing functions at other anchors, including ordinary library
growth, cannot change an item's ID or a dependency's reference to it. Moving an
anchor or changing retained siblings at that anchor can change its ID. These
are diagnostic identities within the selected source closure, not semantic
catalog keys or checked-edit handles. Internal arena indices, ordinary
diagnostic locations, tombstone scope/block metadata and IR names are separate
and retain their existing rules. Both `items[].id` and `dependencies[]` use
this same spelling.

Refused source regions appear separately as
tombstones carrying their exact diagnostic, source extent, scope, recognizable
names and conservative namespace/coherence effects. A surviving declaration
inside a refused region is still blocked; recovery never supplies a substitute
body or proves that an erased binding was absent.

For source-file item recovery, a recognized qualified function, static, trait or
implementation retains its complete refused extent. Leading outer documentation,
attributes, visibility and qualifiers stay attached to the ordinary signature/body
or static initializer through its semicolon. Balanced attribute scanning treats
string contents as data; a static function-pointer type is not a new function.
The original function anchor and its local disambiguator remain catalog
identities, but an unconditional intersection with the full refusal blocks that
function and its dependent replay even if namespace/coherence effects are
separately narrowed.
An authored implementation's member/header extent retains the complete prefix.
This does not prove a scoped-coherence exemption or authorize a recovered suffix.

For a refused authored item or statement, the compiler can separately inventory
declarations by parsing its complete original token extent in a restored parser
context. The inventory includes impl receivers, trait paths and member names,
including declarations inside function bodies and parser-owned macro arguments.
Ordinary type lookup must establish canonical identities before a path can
exclude competition. Unknown expansions, incomplete syntax and missing files
retain their conservative coherence effects. Namespace poison and refusal
overlap still apply, and every independent fact requires ordinary replay and
checking.

A tombstone's additive owner object identifies the innermost containing authored
implementation or trait by exact source span, otherwise its module scope or block.
It is diagnostic metadata, not permission to omit an owner. The tombstone extent
can begin at a leading doc comment; ordinary E_BLOCKED messages retain the
original first-token anchor, and the primary refusal retains its original cause.
The lexer records outer-doc attachment separately from semantic token spelling,
macro matching and provenance. Other refused regions keep their existing starts.
Authored block-local qualified declarations use the same complete extent rule,
including constant initializers with no enclosing function. A refused unsafe
unit-returning function cannot become an independently checked suffix merely
because its signature performs no poisoned named-type lookup. Malformed
signatures and static statements use their complete recovered declaration;
synchronization still preserves the next adjacent sibling.

Macro fragment parsers do not manufacture one authored interval from mixed
definition and capture provenance. A recovered diagnostic makes item, statement,
block and expression materialization fail. Diagnostic expansion restores the
whole failed invocation checkpoint, including writes to existing captures and
ancestor origin records, then retains the complete authored root invocation and
its genuine first cause. Successful outer syntax can remain after an inner
failure, but that root refusal prevents independent suffix admission. Matcher
probes also roll back before a later arm can run.

The expression-only checked-edit parser returns its first recovered diagnostic
before publishing a Program. Complete candidate expansion checks invocations
left unexpanded by that parser. Failed dry-run and apply operations retain the
source bytes and leave no pending transaction. Unsafe/static/type/trait, borrow,
capability and coherence refusals remain authoritative.

A complete authored match whose first refusal is a capability error can have an
empty declaration/coherence footprint. The compiler waits for ordinary parsing
to publish its enclosing blocks and parameters, then probes the complete match
transactionally. It composes every arm, guard, scrutinee and nested block; it
recursively parses all arguments of the parser-owned print/println/eprint/eprintln
and panic intrinsics. Pattern-position macros retain their existing no-item
contract, but their unknown binders do not certify local value reads. Ordinary
method names on lexical receivers are not resolved by this syntax proof.

Every declaration/qualifier or attribute token is inspected before the probe,
including tokens a syntax-only parser could otherwise skip. Opaque expression or
statement producers, nonlocal/unproved value paths, unsupported type inputs,
malformed delimiters and recovered probe errors preserve the original wildcard
footprint. Imports and uncertain producers in the lexical context also retain
conservative handling. Mutually refused matches in one block and desugared
conditional binders can remain conservative; no broader recovery is promised.
A successful proof changes only namespace/coherence flags. Exact source extents,
owners, names, primary causes and unconditional overlap checks remain unchanged;
the refused match and its containing function are still refused. Complete parser,
arena and prior provenance state is restored before publishing that diagnostic
fact. This does not grant static storage, unsafe code, ambient output, unchecked
IR, execution or checked editing of the whole refused source.

For a refused static owner, recovery retains the authored name, owner and exact
cause. The literal table footprint probe uses complete authored tokens through
the final semicolon and records only empty declaration coherence. Unfinished
prefixes, opaque producers and unproved boundaries retain uncertainty.

Unsafe blocks remain unsupported. A complete authored `unsafe { ... }` block or
`let [mut] NAME = unsafe { ... };` statement can prove only an empty declaration
coherence footprint. Namespace poison, names, lexical owner, exact extent and
original unsafe diagnostic remain unchanged. An unrelated method may then be
checked independently; the unsafe owner and its dependents remain blocked.

Before probing, the compiler inspects every token for declaration/qualifier
keywords, attributes, macro bangs and opaque captures, including tokens inside
nested blocks, arguments and type inputs. The exact unsafe wrapper is excluded
from this scan; nested unsafe/async forms are not. A complete ordinary block
parse then verifies the guarded body syntax under a full parser checkpoint.
All token, arena, prior provenance and recovery state is restored before the
coherence fact is used. Ordinary paths and calls need no independent name lookup
for this fact, because their namespace uncertainty is retained.

Typed/destructured bindings, let-else, unclosed prefixes, attached outer docs,
generated/fragment contexts, declaration-producing syntax, malformed bodies and
forms the ordinary block parser refuses stay conservative. Every bang token is
excluded, including unary logical negation; this is a precision boundary for
refused source, not a change to accepted expressions. Recovery after a bare
block still retains any subsequent unproved postfix/operator producer. Existing
member-coherence overrides and whole-item overlap remain authoritative. This
proof never enables unsafe calls, raw memory operations, target-feature code,
whole-source IR/native publication, execution or checked edits.

The independent population covers scalar constants, primitive and view types,
tuples, arrays, ordinary local control flow and direct calls to eligible source
or library functions. Plain generic parameters use ordinary rigid checking.
Supported explicit generic bounds include the intrinsic bounds recognized by
ordinary generic checking and exact plain declared trait contracts. An inherent method can replay the authored implementation
header, its complete selected member and the closing delimiter. A refused
sibling body can stay outside the closure when the retained headers prove
distinct member identities and its recovery cannot add implementations.
Associated constants stay outside this closure when unused. A refused member
header blocks the owner. A semantic refusal located in an authored inherent
body can also trigger the item report. A trait method replays the complete
implementation. A declared trait can use an exact primitive scalar receiver.
Borrowed receivers over nongeneric source structs can use
direct named and tuple fields of primitive type. The replay includes the
receiver layout and its supported scalar derives, required trait signatures,
the exact scalar trait application, and an applicable source destructor.
Other nominal operations and receiver forms retain complete-context boundaries.

A separate certificate checks an authored trait default with an unused borrowed
`Self` receiver. The trait must have no generic parameters, supertraits, where
predicates or associated constants. Associated types must be plain opaque
declarations, with no bounds, defaults or generic parameters. The complete owner
must have unambiguous, nonoverlapping member extents and no recovery, generated
ownership or macro producers. Other signature and body inputs use the existing
independent subset; receiver values, associated projections and dispatch remain
outside this certificate.

Replay retains the exact trait header, all associated declarations, the selected
method and the closing token. It removes only whole unselected method extents,
preserves source positions and configuration, and authenticates the original
trait-name binding again. The ordinary generic checker proves the body for rigid
`Self`, followed by the ordinary IR checker. This proves only that individual
default body; omitted sibling signatures are still required for whole-trait or
implementation checking. The resulting method fact cannot enter another
function's call or pattern dependency closure, including recursive edges.
Unsuccessful attempts retain the previous blocked record and cause. Ordinary
whole-source diagnostics, execution and publication refusals remain unchanged.

#### Complete nominal declarations

When an existing partial check remains blocked, a separate selection attempt can
replay a complete authored struct, enum or type alias and its declaration closure.
The earlier successful item facts retain their original dependency records.
Named, tuple and unit layouts include every field and variant type, literal
array length, supported generic bound and plain parameter where predicate.
Each declaration is inspected in its own generic and Self context, independently
of same-spelled parameters in the caller. Explicit lifetime arguments remain
subject to ordinary region checking. Defaulted, const and implicit generic
parameters, callable types and unproved applications remain explicit boundaries.

A selected nominal family includes all complete inherent implementation blocks,
their constants and every method body, plus applicable builtin implementations
which can affect copying, comparisons or destruction. Distinct inherent member
blocks can coexist. Same-name members require direct exact nominal targets with
provably distinct closed scalar argument vectors; aliases cannot establish this
disjointness. Unknown receiver identities, overlapping names, refused members,
poisoned types and opaque declaration producers keep the family blocked.
A selected declared-trait implementation also retains its complete supported
trait contract and refuses unproved overlapping implementation headers.
Declaration visitation only deduplicates source; ordinary generic and independent
IR validation still decide recursive layouts, method bodies and trait premises.

Concrete field and method syntax uses scoped source identity from parameters,
annotated locals, exact constructors and unambiguous function or inherent-method
results. A shadowing binding or hoisted import clears that identity; exiting a
nested block restores the outer scope. Result identity is retained only when all
potential inherent providers agree. This is source selection, not an additional
type inference engine: the ordinary compiler decides argument substitution,
reference adjustments, field validity and method ranking.

Known unrelated declared traits do not affect structural field access. A
potentially applicable declared trait that supplies the requested method name,
including a default or blanket/reference implementation, blocks a concrete call
until its implicit lexical trait-import dependencies can be authenticated.
Nominal division, shifts, `+=` and indexing remain blocked pending selection
of their declared contracts.
Associated constant value references remain blocked until the original member
binding can be authenticated; complete unused literal constants still replay.
Nominals produced by macros and declarations nested inside functions remain
boundaries. Compiler-owned derives retain their complete generated members as
described below.

Replay authenticates declaration owners, enum and alias identities, constructors,
variant/struct patterns, selected imports and complete implementation extents
against the original catalog. Every member enters the ordinary dependency graph.
A failed attempt can refine a nominal inspection reason while retaining its
original source-linked cause; it cannot append a new ordinary diagnostic or
promote an incomplete replay to a local type verdict. Whole-source execution,
IR/native publication and checked edits keep their complete-source boundary.
The focused `tools/partial-nominal-test.sh` suite exercises admitted and poisoned
closures, both execution engines, publication/edit refusals and independent
report mutations. Its required route has a five-minute watchdog; the optional
Rust comparison remains in `witness/check.sh`.

The container footprint can also replay a direct primitive `str::to_string`
call selected by ordinary lowering. It records the actual source constructor
at the method expression and checks the complete `String::from_str` call graph.
A module constant used in that closure needs its actual ordinary value path,
an exact unassociated declaration, a canonical shared `str` type and a string
literal initializer. Known competing constructors and unresolved implementation
targets retain their existing boundaries. Every owned cleanup in the reachable
IR still has to pass the container audit, including cleanup in the caller of a
text conversion. The replay establishes a diagnostic item fact. Whole-source
execution, publication and editing still require complete checking.

##### Compiler-owned derives

An authored struct or enum can retain the derives already implemented by the
ordinary compiler during complete nominal replay. This adds no new derive
semantics or independent type checker.

| Derives | Replayed declaration |
| --- | --- |
| Copy, Clone, PartialEq, Eq, PartialOrd, Ord | Exact original attributes and complete nominal fields, with ordinary structural and generic validation. These derives introduce no source methods. |
| Debug, Hash | Complete parser-generated implementation and method for a struct or enum, together with the original declaration and every field/variant input. |
| Default | Complete parser-generated implementation and method for a struct. Enum Default remains an ordinary compiler refusal. |

The selector identifies only the expected parser-owned implementation and its
single generated method. It verifies the original request, owner, module,
method name and source anchor; duplicate or unrecognized generated owners
refuse. Exact attributed-source replay must reproduce the complete implementation
and method population in parser order. Every generated function is mapped back
to its original declaration identity. Default and Debug retain the nominal
anchor; Hash retains its requesting attribute anchor, including when siblings
share a source location. After resolution, the independent source-origin
validators authenticate generated bodies, qualified calls, fields and variant
order again. Ordinary generic checking and the IR checker remain authoritative.

Generated standard paths retain their original canonical library bindings and
lexical lookup traces, including selected imports. Those traces must match after
replay; dropping a shadowing standard namespace cannot change the selected
meaning. The derive closure reparses the complete already-loaded library support
from exact source extents and preserves its function identities and imports.
This support is parsed once for the report and cloned for each derived closure;
all replayed library bodies undergo the ordinary item checker. It obtains no new
source files or ambient authority. User field and container selection retains
its existing complete-source boundaries.

Poisoned or unknown fields, invalid field trait premises, unsupported/custom or
duplicate derives, macro-generated or nested nominal owners, refused declaration
producers and refused library support remain blocked. Applicable authored derive
competitors and unproved source implementations affecting field or library helper
providers also remain boundaries. A distinct direct source nominal can prove
irrelevance; aliases and unknown targets cannot. Unrelated declared traits retain
the ordinary lookup rules. Concrete declared-trait calls still require their
existing implicit trait-scope evidence.

A complete generated method or an existing supported consumer can receive an
independent checked item fact. Every generated method enters the ordinary
selection dependency graph, and earlier completed item records keep their exact
objects. Refused roots still cannot execute, publish IR/native output or accept
checked edits. The focused `tools/nominal-derive-test.sh` suite covers both engines,
shared anchors, generic and enum consumers, original refusal preservation,
negative provider controls and independent report mutations. Its required gate
route has a five-minute watchdog; the optional Rust matrix is in
`witness/check.sh`. The [compiler-owned derive census contract](real-programs.md#compiler-owned-derives-in-refused-roots)
records the retained boundaries and verification context.

#### Complete plain trait contracts

A plain declared bound can replay its complete authored trait: every required
method signature, every default body, plain supertraits and opaque associated
type declarations. Supported associated bounds join the same declaration
closure. Associated constants, associated defaults, generic associated types
and retained method attributes remain explicit boundaries. Relaxed bounds,
outlives clauses and unsupported signature types retain their existing
refusals.

Every selected declaration passes the original overlap, namespace poison,
import and ownership checks. Nested or generated trait owners cannot be moved
into a module by recovery. Replay authenticates the same trait-name binding in
both original and projected catalogs, preserves complete source extents, and
follows free helpers, library bodies and constant dependencies. Module constant
types and initializers are inspected in their own context, with no caller
locals or generic receiver evidence. Visitation only deduplicates source;
ordinary constant, generic and independent IR checking still reject cycles,
ambiguous contracts and invalid bodies.

A direct method call can use an unchanged parameter whose type names the
selected plain bound, including a borrowed parameter. Local bindings, patterns
and hoisted imports clear that receiver evidence; leaving a nested scope restores
the outer binding. Known extension traits retain the ordinary precedence of an explicit bound's
method, including a different trait's blanket implementation. Unresolved or
poisoned implementation heads/targets and recovery that could hide another
implementation remain refused. Competing builtin/declared method names and
receiver forms without evidence stay conservative. Explicit closed-scalar applications of
free generic functions retain matching authored implementation methods as
ordinary dependencies. Their existing implementation and coherence checks must
still pass; source selection never chooses a winner among competing headers.
An empty implementation with no selected methods supplies no implementation
witness. Ordinary checking still decides the validity of qualified abstract
calls and inherited associated projections.

The earlier unused-borrowed-`Self` certificate remains a separate body fact.
It can succeed when a whole trait contract cannot, and cannot satisfy a caller's
trait or implementation obligation. Complete-contract roots are likewise kept
out of ordinary free-function dependency edges. Failed attempts retain the
previous trait-method blocked record and cause; caller failures preserve their
actual dependency or complete-context boundary. No item fact authorizes
whole-source execution, native/IR publication or checked edits.

The [focused suite](../tools/trait-contract-test.sh) checks exact partial
inventories in both debug configurations alongside execution, publication and
checked-edit refusals, ordinary source/IR values, provider and library controls,
and independent oracle mutations. Inventories specify every authored identity,
extent, status, cause and ordered dependency. The optional Rust matrix remains in
[witness/check.sh](../witness/check.sh); the required suite has a five-minute
watchdog.

#### Applied trait contracts

A rigid definition may replay a declared trait with explicit positional type
arguments. Inspection follows each argument and the exact lexical trait binding,
retains the trait's generic parameters and supported predicates while inspecting
every member, and replays all required signatures and default bodies. It
checks the complete selected library from the original loaded source when one was
selected. Associated equality inputs and the existing associated declaration
boundaries remain explicit.

Potentially overlapping blanket or unresolved source receivers and refused
coherence block this replay. Complete nominal and trait availability checks
still apply where the definition demands them. A fact about the rigid definition
does not supply a callee's concrete implementation closure.

Ordinary call lowering sends `Self::member(...)` on a symbolic or primitive
receiver to associated-function selection. A default's checked trait application
also identifies the argument-specific witness at a concrete receiver, where a
same-named variant or inherent member cannot replace it. Calls written for a
nominal receiver still check variants in the ordinary order.

Unloaded modules occupy their written names and poison dependent imports with
their loader causes. A failed import with a complete tree contributes its
ordinary aliases, including grouped and terminal `self` imports. A complete
import can poison the type and trait names used by an implementation header.
The ordinary resolver records each observed qualified slot, its namespace,
visibility and any selected import leaf. Exact leaf failures stay attached to
their own aliases. Selected module imports replay their authored statements;
module globs trace each selected spelling and namespace through the exact
exported slot and its reexports. The full original catalog establishes explicit
over glob precedence and refuses a used ambiguous slot before projection.
Unknown or poisoned glob targets keep their original refusal ownership.
Block-local use trees are reparsed with the complete owning function. Every
leaf must match its original statement and lexical owner before unused leaves
are removed from the diagnostic projection. Grouped statements retain their
first selected leaf. All recorded positive and negative lookups, including binding
patterns, are checked again against the projected catalog. Synthetic inherited-local
probes inspect only the owning block's import slot and preserve genuine poison;
they never invent a use-site diagnostic or inherit an enclosing import conflict.
Absent block slots are checked again, because a reduced glob can expose a hidden
member. Unclassifiable binding patterns retain a complete-context boundary rooted
in an actual source refusal. A local may shadow an imported function; its source
antecedent remains in the recorded closure.
Replay requires unique module owners and structural block ancestry, independent
of arena numbering. It follows each block's own value import before inherited
locals, including macro-generated locals, and restores local precedence after
each same-block binding's initializer. Selected declaration spellings preserve
macro source identity when projection renumbers expansion contexts. Empty local
use trees and enum glob targets remain explicit replay boundaries.

Coherence compares retained headers by exact receiver identity, trait
declaration and closed scalar arguments. A balanced refused member with a
plain prefix and no nested declaration producer carries its implementation
header as its coherence footprint. Disjoint receivers and applications can
still check. A possible overlap blocks the affected item with the upstream
lookup failure or the location of the competing header. A refused item macro
with a locally established textual definition can bound its footprint when the
exact selected transcription is a complete sequence of plain functions. The
invocation retains its original diagnostic and poisons each produced name.
The proof checks tokens inside every delimiter for implementations, attributes,
nested macro producers and opaque captures. Uncertain selection or declaration
boundaries, opaque producers and unloaded modules keep conservative poison.

Each eligible function and its transitive call and destructor dependencies are reparsed
from their original loaded source bytes, preserving source coordinates and
configuration. Type, constant, trait and direct-call bindings must agree with
lookup in the original declaration context. Selected library bodies participate
in the closure even when they are demanded only by an abstract definition.
Scalar layout queries replay their value-namespace path and type arguments
before ordinary resolution produces the literal.
A local expression macro with one authored producer replays exact definition
bytes and invocation tokens through normal expansion. The rule, destination
and token origins must agree. The reconstructed closure passes ordinary
resolution, elaboration and independent checking, yielding an item diagnostic
fact only.

| Item status | Meaning |
| --- | --- |
| `checked` | The complete eligible dependency closure passed ordinary checking with its recorded source bindings preserved. |
| `blocked` | A source refusal, failed dependency or unproved context prevents an independent conclusion. The row records a source-linked cause and the reason; a conservative boundary does not invent a new semantic refusal. |
| `rejected` | Ordinary checking established a local type or borrow refusal with complete primitive inputs. This does not follow merely from a diagnostic pointing into a reduced replay. |

Structural forms may receive `checked` only after successful ordinary replay.
If any function in the selected closure uses references, text, tuples, arrays
or slices, a failed replay remains blocked: omitted library helpers or source
operator implementations can otherwise masquerade as a local type error.
Macro, trait and coherence dependencies outside this bounded population remain
explicit context requirements. No partial result clears the original source
errors, changes capability requirements, or authorizes execution. Other commands
and checked-edit transactions retain their complete-source admission boundary.

## World and capabilities

### Standard values beside capabilities

Authority follows an operation and its owned capability, not the spelling of a
module. Importing `std::time`, `std::net` or `std::io` grants nothing. The following
types are ordinary checked library source: their constructors and methods use
only supplied values, normal checked allocation and borrowed views. They add no
runtime operation, host import or IR privilege.

| Ordinary values | Checked surface | Ambient surface still refused |
| --- | --- | --- |
| `std::time::Duration` | Normalized `u64` seconds and `u32` subsecond nanoseconds; `new`, `from_secs/millis/micros/nanos/mins/hours`, `as_secs`, `as_millis/as_micros/as_nanos`, `subsec_*`, `is_zero`, checked/saturating arithmetic, `abs_diff`, `Default`, ordering, `Hash`, `Debug`, addition, subtraction, multiplication and division by `u32`, their assignment operators and `Sum<Duration>`. The supported `f32` and `f64` constructors/conversions and arithmetic preserve Rust rounding, including ties to even when converting seconds. | `Instant`, `SystemTime` and clock reads. Pass a `Clock` or already obtained numeric time explicitly. |
| `std::net::{Ipv4Addr, Ipv6Addr, IpAddr, SocketAddrV4, SocketAddrV6, SocketAddr}` | Numeric constructors, octets/segments, IP/port accessors and setters, ordinary conversions, `FromStr`, `Display`, `Debug`, ordering and `Hash`. Parsing never performs name resolution. | `TcpStream`, `TcpListener`, `UdpSocket` and `ToSocketAddrs`. An address does not authorize connecting or listening. |
| `std::io::{Error, ErrorKind, Result}` | All 39 stable ErrorKind variants, including `WouldBlock`; matching, equality, hashing and formatting. `Error::new/other` own text from `&str` or `String`; `Error::from(ErrorKind)` stores a kind. `kind()`, `Display` and `Debug` do no I/O. `io::Result<T>` is the ordinary `Result<T, Error>` alias. | `Read`, `Write`, inherited `stdin/stdout/stderr`, and `Error::last_os_error`. Existing explicitly granted I/O helpers continue returning their original errno results. |
| `std::io::IoSlice<'a>` | A Copy/Clone borrowed byte view with `new`, `advance`, `len/is_empty`, shared dereferencing and slice Debug. [Byte indexing](../tests/conformance/library_impls/io_index.vva) and [`as_ref`](../tests/conformance/library_impls/io_as_ref.vva) use the underlying slice. Direct `Index<usize>` and `AsRef<[u8]>` bounds on IoSlice fail. Advancing past the end traps. Ordinary loan and view-container rules apply. | No vectored I/O operation, descriptor, foreign `iovec` layout or authority is implied. |

The effectful paths retain `E_CAPABILITY` and their existing help text.
Resolution also checks genuine imported namespace aliases; aliases of `Error`
retain its ambient-errno refusal. Unrelated user types with the same member
spelling retain their own ordinary meaning.

`Duration::as_millis/as_micros/as_nanos` return exact `u128` totals across the
complete Duration range; milliseconds and microseconds discard the smaller
subsecond fraction. `Ipv6Addr::to_bits/from_bits` and ordinary `From`
conversions in both directions preserve the complete u128 numeric address,
with the first network-order segment in the most significant 16 bits. These
operations are ordinary source arithmetic and add no capability or runtime hook.

Pure methods outside the represented surface remain ordinary unsupported-method
refusals, not capability claims. Duration's f32 methods are listed under
[single-precision floats](#single-precision-floats).

Duration [Debug precision](../tests/conformance/std_values/duration_precision.vva)
counts fractional digits in the unit chosen before rounding. Ties round to even.
For example, formatting 999,999 nanoseconds at two places gives `1000.00µs`.
The sum of durations checks whole seconds on each item. It carries nanoseconds
into seconds when the nanosecond accumulator would overflow or
[after the iterator drops](../tests/conformance/std_values/trap_duration_sum_drop.vva).

Error text is a deliberately closed constructor contract in the private source
module. Arbitrary boxed error objects, error chains/downcasts and explicit raw-OS
error construction are not implemented. `raw_os_error()` returns `None` for
the implemented kind/text values; `last_os_error()` remains effectful and refused.
There is no eager formatting of arbitrary `Display` objects into an error.
ErrorKind and kind-only Error messages display without padding; custom text uses
String formatting.

IPv4 parsing rejects leading zeroes and signs. IPv6 parsing admits at most one
`::`, requires it to replace at least one segment, and permits a dotted IPv4
tail only at the end. Formatting uses the first longest zero run of length at
least two and dotted IPv4 for mapped addresses. Socket IPv6 parsing requires
brackets and permits a numeric `u32` scope; ports and scopes permit leading
zeroes but no signs. Flowinfo participates in equality, ordering and hashing,
but Rust's display format omits it: a format/parse round trip resets nonzero
flowinfo to zero. Zero-flowinfo values round trip exactly.

[Value and refusal controls](../tests/conformance/std_values) run through source
and serialized IR on both engines. `tools/std-values-test.sh` pins exact located
refusals; its optional Rust opt0/opt3 comparison is run from
`witness/check.sh`. The stored seed compiles compiler source against its own
embedded library, and the candidate checks these new library bodies normally.

Entries take owned Arguments, Environment, ExitStatus, Stdout/Stdin/Stderr, Terminal, Directory/ReadDirectory, Unix-connected File, Image, ForeignCommand, NullDevice, Listener, Connector, TcpPort, TemporaryFiles, Readiness, Process, Clock, Entropy, Stop or Threads; no parameters; or a sole World declaring implicit full authority.
Except for Threads (optional NAME=WIDTH, default 1), build/run require --grant NAME for each parameter. Directory/ReadDirectory take NAME=PATH or NAME=env:VARIABLE, ForeignCommand NAME=/absolute/executable, Image NAME=CHILD_ELF authenticated with --image-key, Environment NAME=VARIABLE, Listener/Connector NAME=IPv4:PORT, and File NAME=unix:/absolute/socket or NAME=unix:env:VARIABLE; TcpPort NAME=PORT (1..65535); others have no payload. Only Listener permits port zero. build embeds descriptors; handles are acquired at startup.
Directory/ReadDirectory's env:VARIABLE selector resolves only that named variable at invocation/startup; absent or empty fails with errno 2, without a default or directory creation. Reading its path bytes separately requires an Environment grant.
Duplicate, missing required, unknown or malformed grants reject before publication/execution; acquisition failure traps R0007 at entry with the capability kind, granted value, actual operation and symbolic/numeric errno, e.g. `Listener 127.0.0.1:8798 bind: EADDRINUSE (98)`. Listener can rebind after TIME_WAIT; an active listener still excludes it.
Ordinary build/run rejects ReadFile/Child/Channel/Worker/ReadRegion/ForeignSession/borrowed/aggregate entry parameters. A File entry grants exactly a Unix socket connection; ordinary file-path grants remain refused. Acquire other derived owners from explicit grants. Transfer-only child images follow the child image ABI; Image.spawn currently admits exactly one owned Channel slot.
All capability types, including World, File and Child, are affine, without constructors or Copy/Clone/Data/Send/Sync implementations. Names, integers or casts cannot forge authority. IR checks each operation independently; methods below exclusively borrow receivers, and derived owners can outlive those borrows.

| Form | Result and authority |
| --- | --- |
| World.args(), Arguments.args() | Vec<Vec<u8>> excluding argv0; preserve empty arguments and arbitrary bytes. |
| Environment.get() | Option<Vec<u8>> containing only the granted variable's invocation/startup value: None for absent, Some(empty) for empty. No name argument, ambient lookup or enumeration. |
| World.stdout()/stdin()/stderr() | Corresponding inherited stream capability. |
| std::io::raw_terminal(&mut Terminal) | Result<RawTerminal<'_>,i64> saves standard input settings. The guard offers size(), wait(milliseconds), and consuming restore(). Dropping the guard attempts restore. See [terminal scope and host cleanup](terminal.md). |
| std::io::terminal_size(&mut Terminal), std::io::terminal_wait(&mut Terminal, milliseconds) | Result<(usize,usize),i64> in columns and rows, or Result<bool,i64> for input readiness. At most one Terminal per entry. Grant Stdin separately to read bytes. |
| World.directory(path) | Result<Directory,i64> acquiring a root. |
| World.listen(address,port) | Result<Listener,i64> binding a numeric IPv4 TCP endpoint. |
| Listener.accept()/accept_nodelay(), port() | Result<File,i64> owning a blocking connected stream. The TCP-only accept_nodelay disables Nagle. port returns Result<u16,i64> for the bound TCP port. |
| World.connector(address,port), Connector.connect() | Result<Connector,i64> authorizing one numeric IPv4 TCP destination; Result<File,i64> connecting only there. |
| World.tcp_port(port:u16), TcpPort.connector(address:&str) | Result<TcpPort,i64> for a nonzero outbound TCP port; Result<Connector,i64> selecting a run-time numeric IPv4 address on exactly that port. Multiple TcpPort grants express an allowed port set without World; no listening, arbitrary port or name-resolution authority is implied. |
| Connector.connect_deadline(deadline:usize) | Result<File,i64>; connect only to the same destination before an absolute monotonic nanosecond deadline, using nonblocking connection and kernel readiness. The returned File is blocking; callers may explicitly set_nonblocking(true). |
| World.unix_connect(path), Directory.unix_connect(path) | Result<File,i64> for a nonblocking Unix stream; World requires an absolute pathname, Directory confines resolution to its held root and pins the socket inode before connecting. |
| World.unix_listen(path) | Result<Listener,i64> binding an absolute Unix stream pathname for nonblocking accept and listener readiness. |
| World.pipe() | Result<(File,File),i64> owning the read and write ends of a fresh anonymous byte pipe, in that order. |
| File.send_message(bytes,files,deadline) | Result<usize,i64>; send raw bytes and an owned Vec<File>, consuming every supplied owner on every outcome. Positive partial success transfers rights once. |
| File.receive_message(bytes,descriptor_limit,deadline) | Result<(usize,Vec<File>),i64>; receive raw bytes into &mut [u8] and fresh close-on-exec owners. Truncation closes all delivered rights and leaves the buffer unchanged. |
| World.readiness() | Result<Readiness,i64> owning a wait set. |
| File/Listener.set_nonblocking(bool) | Result<(),i64>; would-block reads, writes and accepts return errno 11. |
| Readiness.watch_file(&mut File,token,interest) | Result<(),i64>; add/update a watch, usize token, u8 interests 1 read and 2 write; zero watches full close/error only. |
| Readiness.watch_listener(&mut Listener,token)/watch_stop(&mut Stop,token) | Result<(),i64>; add/update acceptance or unread-SIGTERM readiness. |
| Readiness.unwatch_file/unwatch_listener/unwatch_stop(&mut handle) | Result<(),i64>; remove a watch without consuming the handle or retaining a language view. |
| Readiness.wait(&mut Clock,deadline) | Result<Vec<(usize,u8)>,i64>; absolute monotonic nanoseconds, events 1 read, 2 write, 4 closed, 8 error. |
| World.process()/clock()/entropy() | Process, Clock or Entropy capability. |
| Entropy.fill(&mut [u8]) | Result<(),i64>; Fill from kernel getrandom on Linux or getentropy on macOS. Retry EINTR and short reads. |
| World.stop() | Result<Stop,i64>; claim SIGTERM and own a nonblocking signalfd. |
| Stop.requested()/target() | Result<bool,i64> with sticky observation; Result<u32,i64> identifying this execution's signal endpoint. |
| World.temporary_file(), TemporaryFiles.temporary_file() | Result<File,i64>, fresh anonymous read/write storage. TemporaryFiles is an entry-only factory granted by `--grant NAME` with no payload; it has no named-path, inherited-stream or executable authority. |
| World.stdin_file()/stdout_file()/stderr_file() | Owned inherited-stream duplicate, preserving closed streams. |
| World.open_executable(path) | Result<File,i64>, a File opened O_RDONLY and close-on-exec for a host program, resolved like World.directory (host links follow). Use it for Process.spawn_file; a Directory grant never follows a link. It is an ordinary File, initially read-only rather than an immutable capability: opening checks no execute permission, spawning does. |
| World.executable() | Read-only running executable at fresh offset; checked interpretation prepares a native image lazily, unchecked IR returns ENOSYS. |
| World.set_exit_status(u8), ExitStatus.set_status(u8) | Set normal status and continue cleanup/execution; last value wins. |
| Directory.open/create(path), open_regular(name) | Open for reading or create/truncate a File. open_regular accepts one basename, rejects symlinks/nonregular leaves before data access, and reopens the retained inode read-only. |
| Directory.create_new/open_append(path), sync() | Result<File,i64> for exclusive create or create/atomic append (final symlink rejected); Result<(),i64> for directory fsync. |
| Directory.create_private(path), File.set_private() | Result<File,i64> for exclusive creation with initial mode 0600; Result<(),i64> for fchmod to exactly 0600. |
| File.sync()/truncate(length)/lock_exclusive()/lock_wait() | Result<(),i64>: fsync, set byte length, or advisory exclusive flock (nonblocking lock_exclusive; blocking lock_wait). Locks last until the final duplicate closes; lock_wait retries EINTR. |
| Directory/ReadDirectory.open_directory(path), list() | Corresponding descendant directory capability; Result<Vec<Vec<u8>>,i64> names excluding dot/dot-dot, unspecified order. |
| ReadDirectory.open(path) | Result<ReadFile,i64> for a regular file only, without first data-opening a FIFO/device. ReadFile has no write, mode, lock or writable-conversion operation. |
| ReadFile.len() | Result<usize,i64> byte length of the held regular file, independent of its cursor and modification time. A negative size fails with 75. Replacing the name leaves this handle on the old file. Changes to that file in place can still affect later reads. |
| ReadFile.read_at(&mut [u8], offset:usize) | Result<usize,i64> count from an absolute byte offset. This leaves the sequential cursor unchanged and fills at most the supplied slice. Short reads leave the suffix unchanged. A nonempty buffer gets zero at EOF. An offset above 2^63−1 fails with 75. Both methods exclusively borrow the ReadFile. [Range example](../examples/darkhttpd/README.md) |
| File.seek(offset:i64,origin:u8) | Result<usize,i64> position; origin 0 start, 1 current, 2 end; other values fail errno 22. O_APPEND still places every write at the then-current end. |
| File/ReadFile.modified_nanoseconds() | Result<usize,i64> Unix mtime from the same held inode; nonregular descriptors fail 22, pre-epoch/overflow timestamps fail 75. Atomic pathname replacement does not retarget the handle. |
| Directory.create_directory/remove/remove_directory(path), rename(old,new), rename_new(old,new) | Create directory, unlink entry, remove empty directory, or rename within root. rename may replace; rename_new accepts basenames in one held directory, never replaces an occupied destination, and has no replacing fallback. |
| std::io::directory_identity(&mut Directory) | Result<[u8;16],i64> with little-endian device/inode of the currently held kernel directory. |
| Stdin/File/ReadFile.read(&mut [u8]), read_to_end() | Result with short-read count or collected bytes; zero is EOF for nonempty buffers. |
| File.write/write_all(&[u8]) | One-write count or complete-write Result. |
| File.duplicate()/readonly() | Duplicate sharing offset/state; or read-only reopen with independent zero offset. Closed remains closed. |
| File.rewind()/set_executable()/seal() | Seek zero, set mode 0755, or permanently seal writes/growth/shrink/seal changes on anonymous storage, including every alias. All return Result<(),i64>; ordinary files cannot seal. Neither mode nor seals grant executable admission. |
| Stdout/Stderr.write(&[u8]) | Complete write or R0007 at the call with stream kind, inherited descriptor, write operation and symbolic/numeric errno. |
| Clock.nanoseconds()/unix_seconds()/unix_nanoseconds() | Result<usize,i64> monotonic nanoseconds for deadlines; Result<i64,i64> CLOCK_REALTIME seconds; Result<usize,i64> CLOCK_REALTIME nanoseconds. Realtime may jump; unix_nanoseconds returns errno 75 for negative or unrepresentable time. |
| ForeignCommand.run(&mut ReadDirectory,&mut NullDevice,&[Vec<u8>],duration_ns:usize) | Result<ReadFile,i64> framed exit/deadline/stdout/stderr; std::foreign::decode consumes it. Synchronous, nonzero duration; absolute deadline begins before setup; every child is killed/reaped before return. |
| ForeignCommand.image() | Result<ReadFile,i64> fresh read view of immutable transformed initial ELF for checked SHA256; no execution or raw writable image access. |
| std::foreign_session::{start,exchange,finish,idempotent_request} | Start derives affine ForeignSession from ForeignCommand, ReadDirectory and NullDevice; exact response framing, one request deadline and transactional output; finish/drop reap, bounded restart is explicit library policy. [Exact contract](programs-foreign-session-contract.md). |
| Image.spawn(deadline)/buffer(bytes); Worker/Channel.send/receive/send_file/receive_file; Worker.wait/terminate/result; File.map_readonly(), ReadRegion.bytes()/len() | Authenticated attached workers, deadline-bound byte packets and moved File values; sealed immutable shared bytes with checked owner loans. ReadRegion methods share-borrow; other receivers borrow exclusively. [Types, results, lifecycle and remaining message-identity gap](ir.md#isolated-workers-and-immutable-regions). |
| Process.spawn_file(executable,&args,stdin,stdout,stderr,result) | Result<Child,i64>, explicit executable File, argument byte vectors and four File streams; result maps to descriptor 3. |
| Child.wait()/try_wait()/terminate()/request_stop() | Wait gives exit code or 128+signal (Option when polling); reaped children later fail ECHILD. Signals give Result<(),i64>, affect only the owned child and do not wait. Dropping a live Child kills and reaps it. |

Convenience methods live in library/io.vva, command.vva, read_io.vva and foreign.vva. The loader mounts new typed helper modules beside canonical $std/lib.vva so stored seeds can still build the compiler. Result errors carry positive Linux errno; `std::io::errno_name(errno)` returns its static Linux name (EUNKNOWN otherwise). Explicit matches retain operation/grant context; Result::unwrap never formats generic E. Raw read/write leaves return negative errno. EINTR retries except close, which consumes once.
An entry Directory or ReadDirectory grant requires a path with no symbolic
link components, including when selected through the environment. Relative
paths start at the invocation's current directory. Absolute paths start at
its filesystem root. Grant acquisition retains the selected directory
descriptor. A World directory request uses ordinary host root resolution, and so does
World.open_executable. Ambient host lookup belongs to World: a host's /bin
and /bin/sh may be links, and following them is World authority. A granted
root names exactly the tree it covers, so its descendants never follow a link.

Paths reject NUL; raw paths need exactly one trailing NUL. Descendants use openat2 RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS|RESOLVE_NO_MAGICLINKS: a symlink at any component refuses with ELOOP (40), even one that stays beneath the root, on every host. Only ENOSYS selects anchored openat component traversal, which also follows no symlink and is otherwise stricter: absolute paths, parent/empty components and every symlink reject there, while openat2 admits an in-root `..` and empty components such as sub/../file or sub//file (an intermediate link may report ENOTDIR (20)); held directories retain their inode across rename. The routes prove different things: openat2 is one kernel-scoped lookup beneath the held descriptor, while the fallback authorizes each step from a directory descriptor it already holds, which shows descent through those inodes but not continuous reachability from the original root while another process renames directories across its boundary. Neither route removes mount or hard-link aliases, and unlink/rename act on a basename entry without following it. The fallback allocates the actual path length, with no guessed path/component limit. Removal, rename and directory creation derive a parent then validate the basename. Ordinary new files/directories use 0666/0777 subject to umask; create_private uses 0600 subject to umask atomically, without an initially broader permission window. set_private sets exactly 0600 regardless of umask, permitting owner read/write after restrictive creation and restricting future opens; it cannot revoke already-open descriptors.

Unix stream grants resolve only the specified socket pathname, or the specified environment selector at invocation/startup. Missing/empty selectors fail with errno 2; a pathname must be absolute, NUL-free and shorter than 108 bytes. There is no inherited-descriptor integer grant or ambient display selection. Directory.unix_connect accepts a descendant path, rejects escapes, opens the target with O_PATH|O_NOFOLLOW under the held root, checks that it is a socket (a final link refuses with ELOOP (40), any other non-socket with ENOTSOCK (88), with or without openat2), then connects through that pinned descriptor. The final socket cannot be retargeted by replacing its pathname; a missing /proc/self/fd path returns its OS error without an ambient fallback. Connections and received descriptors use CLOEXEC, preserve closed standard streams, and become ordinary affine File values compatible with Readiness. ReadDirectory has no connect operation. A full Unix listen backlog returns EAGAIN without blocking the event loop.

World.unix_listen requires the same pathname form as World.unix_connect and propagates bind errors, including EADDRINUSE (98) for an occupied path. The nonblocking listener starts with no pending connections, so accept returns EAGAIN (11) until a client connects. `accept` yields a blocking File that supports Unix message transfer and `set_nonblocking`. `port` returns EINVAL (22) and `accept_nodelay` returns EOPNOTSUPP (95) without dequeuing a Unix connection. Closing the listener leaves established streams usable. A successful bind creates a filesystem entry with kernel permissions subject to umask. The entry stays in place when the listener closes or a later syscall fails. The caller can remove it with Directory authority.

World.pipe creates two blocking, close-on-exec Files compatible with Readiness, subprocess streams and descriptor transfer. Use `set_nonblocking(true)` on either end when the caller handles EAGAIN (11). The read end reports readable data and hangup through Readiness. Reading with a nonempty buffer drains outstanding bytes before returning zero once every writer closes. A nonempty write after every reader closes returns EPIPE (32). Reads from a writer or writes to a reader return EBADF (9). `File.readonly` refuses pipes and FIFOs with ESPIPE (29) so reopening cannot create a reader from a writer or block waiting for a peer. Close an endpoint by consuming it with `drop` or letting its owner leave scope. Each explicit duplicate or transferred descriptor keeps its endpoint alive until its final owner closes. Reusing a moved endpoint, including dropping it twice, is a checked ownership error.

The factories use `world_pipe` and `world_unix_listen` in authority ceilings. Ordinary `file_close`, `listener_accept` and `listener_close` account for the returned owners and their use.

Message deadlines are absolute monotonic nanoseconds. Each operation attempts once immediately, then retries EINTR/EAGAIN under that deadline; a ready operation may therefore succeed with an already-expired deadline. A required wait after expiration returns ETIMEDOUT (110). Empty byte buffers return EINVAL (22), including an attempted rights-only send: no marker bytes or private framing are inserted. SOCK_STREAM may split/coalesce application messages. On a positive partial send, only the returned prefix has been written and the rights were sent once; send the remaining bytes with an empty File vector. The local input owners are consumed even on errors, including timeout, so callers that require a retained owner must explicitly duplicate it beforehand. Receive returns owned Files without assuming their kernel kind. Message operations validate AF_UNIX and SOCK_STREAM before transfer: TCP returns EAFNOSUPPORT (97), Unix datagrams return EPROTOTYPE (91), and ordinary files return ENOTSOCK (88). All input owners are still consumed on rejection; ordinary File methods retain their existing kind checks. MSG_CTRUNC, MSG_TRUNC or more delivered owners than the explicit limit return EMSGSIZE (90), close every delivered descriptor, and preserve the caller's byte buffer. A successful receive copies only its returned prefix; zero with no owners is stream EOF. This transport supplies no Wayland parser, object identifiers, protocol lifecycle or browser authority policy; those remain source programs.

Entropy.fill blocks until kernel randomness is ready; empty slices succeed. A later error preserves the already-filled prefix and untouched tail; no fallback generator is used.
A successful Stop acquisition blocks SIGTERM for the execution lifetime; failure restores the previous mask and does not claim it. Dropping Stop closes its descriptor without restoring the mask, even after the last Stop drops. Multiple Stops share the pending signal queue; delivery is not broadcast and standard signals may coalesce.
Until its first true, requested() consumes one pending SIGTERM or returns false without blocking; later calls return cached true for that Stop. Its readiness watch reports unread SIGTERM and need not remain readable after consumption.
Native Stop.target is the program PID; interpreted Stop.target is the owned syscall broker PID. The interpreter CLI driver/wrapper PID is not this endpoint: graceful requests must use the published target.
After a successful Stop claim, spawned children and workers restore only the SIGTERM mask bit saved before the first successful acquisition, preserving every other bit. Without a claim the mask stays unchanged; an originally blocked SIGTERM remains blocked.

Captured process files share offsets; rewind before reading. Closed File returns EBADF, drops harmlessly and closes the assigned child stream. Spawn validates NUL-free arguments, chooses argv0 valvalia, clears environment and executes the File with execveat, without PATH/shell fallback; exec failure returns errno. Direct children receive parent-death SIGKILL. No caller slice pointer survives I/O.
File/ReadFile/Directory/ReadDirectory/ForeignCommand/Image/Channel/NullDevice/Listener/Readiness/Stop drops close once; ReadRegion unmaps/closes; Worker and ForeignSession kill/reap/close. Standard-stream drops leave inherited streams open; acquisition preserves inherited closed streams.
TemporaryFiles grants only creation of fresh, initially empty anonymous read/write Files through the same operation as World.temporary_file(). Grant acquisition and destruction perform no host I/O; each temporary_file call exclusively borrows the affine grant, returns an independent owned File, and propagates existing host errors. The File can outlive the grant and retains ordinary File operations, including sealing and typed descriptor transfer. This grant has no path or environment selector, no byte/file-count policy, no implicit stream or executable access, no source constructor or World factory, and no child-image transfer slot. `Image.buffer(bytes)` instead returns sealed immutable storage; a Weston wl_shm pool refuses its writable shared mapping. [Narrow grant and real compositor proof](../bench/anonymous-files.md).

TcpPort is an affine port grant, not a socket. Its port never changes, and each derived Connector snapshots a numeric address with that same port. Grant parsing and World.tcp_port reject zero; construction and destruction perform no network I/O. A browser can take separate --grant http=80, --grant https=443 and --grant dns=53 capabilities, using the last for an explicit DNS-over-TCP client. TcpPort has no child-image transfer slot in this slice.

Connector.connect_deadline checks expiry before opening its destination socket and returns ETIMEDOUT (110) when its deadline expires. One absolute deadline covers setup and every interrupted readiness wait; readiness is followed by SO_ERROR, so refusal returns ECONNREFUSED (111), never a falsely successful File. Every unsuccessful attempt closes its private socket once. It performs no name resolution and retains the exact Connector destination; a separate Clock grant is needed to observe monotonic time when constructing a deadline.

Readiness drops only its wait set. Unwatch before closing a watched descriptor if aliases remain. Wait batches at most 64 events without limiting registrations; expired deadlines poll once.
Read interest reports half-close; drain readable final bytes. Write-only interest does not report peer write-half closure repeatedly.

ForeignCommand admits one immutable initial image, then borrows a read/execute subtree and explicit null device under kernel confinement: no sockets/descendants, credential changes or filesystem metadata mutation syscalls; parent death and deadline kill the child; reexec keeps confinement. The child may create and ftruncate anonymous memfds for scratch and capture memory, and those or its private read/write/seekable output memfds can supply reexecuted anonymous code under the same confinement. Preexisting special files and mutable runtime code inside the root remain available, and outside metadata/clock/entropy remain observable. This is not an authenticated valvalia child. The exact fixed environment and limits are in docs/ir.md.
Generated programs have no ambient filesystem/environment/process imports or source-declared host imports. std::time::http_date formats supplied time; it grants no ambient clock. std::text supplies source-only utf8_lossy (maximal ill-formed subparts), form_decode, escape_html, Unicode whitespace trim and Unicode 17 scalar lowercase_chars (expansions, no contextual final sigma); it grants no effects.
Normal destruction follows the [ownership rules](#ownership-storage-and-views),
including the order for partially consumed arrays. Outputs and statuses stay
distinct from traps. `witness/bridge/output.rs` observes bytes, status and trap
kind separately.

### Declarative source macros

After an expansion refusal, diagnostic recovery leaves the failed invocation
at its consumer and continues through the same ordered traversal. It discards
speculative syntax and restores capture and origin writes at that invocation.
Completed parents, sibling expansions and their authored rule and token
identities are retained. A recovered source closure carries its original
diagnostics and the ordinary refusal.

Source-loading `--stats` counts `macro_expansion_attempts` when a declarative
invocation begins preparation and `macro_expansions` for retained origin
records. These counters cover the traversed source closure.

Module-scoped `macro_rules!` definitions produce ordinary source expressions,
patterns, statement lists or items. Matchers accept literal token trees and
`expr`, `ty`, `block`, `pat`, `pat_param`, `path`, `literal`, `ident`,
`lifetime` and `tt` fragments. `*`, `+`, and `?` repetitions
preserve nesting and require matching
capture lengths when several repeated names are emitted together. Separators,
optional trailing commas, recursive item producers, and nested macro calls are
supported. When a repetition requires input after a comma and the only
following matcher is `$(,)?`, the final comma can end the list. Both a comma
separator and an explicit comma before a capture can introduce another member.
Expression, block, type, pattern, path and literal captures remain opaque when
forwarded. Substitution preserves precedence; later literal-token or identifier
arms cannot inspect them. A `tt` capture forwards any of them as one opaque tree.
A literal `@` is punctuation in a token tree. A repeated `tt` consumes one
punctuation token, opaque fragment or whole delimited group per iteration.
Literal forms follow the ordinary source lexer; unsupported literal
prefixes fail before matching. A literal capture permits unary minus only on
integer or float literals. Negated boolean, string, character and byte-string
literals refuse even when unused or forwarded through an opaque expression;
this explicit boundary does not select a later matcher arm. Literal matcher tokens retain their exact spelling, including raw
string delimiters and byte escapes. Unused expression captures do not expand
nested macros or read includes. Unused type captures do not resolve their names; unused pattern captures do not
expand nested macros. Pattern and path captures retain their grammar category.
Each emitted occurrence gets fresh syntax and ordinary checking at its use site,
including positional `impl Trait` obligations and constructor inference.
Empty nested repetitions retain their outer iteration counts.

A bare `$` is literal only at the end of its current token tree, including a
nested group. It can be captured as `tt`, matched exactly, and forwarded through
self-invocations. Dollar repetition separators follow the ordinary fragment
follower rules. Every template is syntax-checked, including unselected arms
and empty repetitions. Unbound `$name` pairs retain the projected dollar and
reconstruct the identifier from its semantic name: reserved keywords become raw
(`$mut` emits `$ r#mut`), while ordinary names become plain (`$r#name` emits
`$ name`). Bound captures keep their exact token identity. Literal arms distinguish
`name` from `r#name` and keywords from raw identifiers; transparent `ident`
and `tt` captures preserve that distinction. Metavariable names and fragment
specifier names normalize, so `$r#x:r#ident` binds the same variable as `$x`.
Recursion fingerprints, semantic token digests, provenance replay and the unit
token tape retain the complete token spelling.
An invalid generated definition rolls back its producing item invocation and
retains wildcard recovery.

A fragment that cannot begin at the next token lets matching try another arm.
Once its parse starts, a parse error is fatal. A type or path fragment must end at the
matcher boundary or precede `{`, `[`, `,`, `=>`, `:`, `=`, `>`, `>>`,
`;`, `|`, `as`, `where`, or a repetition with allowed first tokens.
Separated repetitions use the same follow set. Nested generic closers can split
`>>`, `>=` and `>>=`: the type owns its consumed prefix, the matcher retains
the suffix, and failed arms or repetition iterations restore the exact input.
Splitting preserves source origins and never joins separate tokens. Pattern
fragments may precede `=>`, `,`, `=`, `if` or `in`; `pat_param` also permits `|`.
`pat` includes top-level alternatives, while `pat_param` parses one non-alternative
pattern. Forwarded opaque patterns retain their original parse. Nullable nested
repetitions must satisfy the following-token rule when skipped as well as taken.
A literal-valued expression capture can supply a pattern; an opaque arbitrary
expression or constant-path expression cannot. Use `path` for a constant or
constructor path. Opaque expressions can still match unused pattern captures.

A `lifetime` capture consumes one lifetime token, including `'static` or `'_`,
and remains transparent through nested calls and `tt` forwarding: literal
lifetime arms can inspect it. Unused captures need no lifetime binding; emitted
occurrences follow ordinary lifetime and borrow rules, and one can name a loop
label, which keeps the capture's context. Repetition lookahead uses the same token classification as
capture matching. A `block` capture parses one braced block and can be forwarded
as a block, expression or token tree. Each use materializes a fresh block,
including in positions that require a block such as an `if` body.
Captures retain their source syntax contexts.
Ordinary names inside parsed captures resolve in the destination
module and `Self` environment. Nested macro calls inside captures retain their
original textual macro scope. Introduced local bindings have a separate syntax
context for each expansion; repeating a binding preserves ordinary lexical
shadowing. Block imports follow explicit block ownership and parent links, so
generated siblings remain separate even when their source anchors coincide.
Constant-initializer checks likewise follow expression ownership.
Unqualified template item names use the destination namespace, while `$crate`
names the defining source crate. Module `#[macro_use]` and `#[macro_export]` expose declarative
macros through source-module scope; exported qualified calls and
`macro_export(local_inner_macros)` retain the defining crate. All resulting
ownership, generic, capability and effect obligations use the normal frontend
and independent IR checker. Expansion adds no runtime operation or checker
privilege.

A `#[macro_export]` macro of the source library is `std::NAME!`. Paths, aliases, groups, globs,
reexports and `extern crate std as NAME` reach it; `core::NAME!`, `std::module::NAME!` and an
unqualified call without an import refuse. A module named `std` hides the library, and `no_std`
crates need `extern crate std`. Library templates name library items through `$crate`.

Ordinary Rust-2021-shaped macro imports and reexports bind existing source
macros without copying their definitions. A textual definition can be exposed
with `pub(crate) use name;`, imported with `use crate::macros::{name as alias};`,
and invoked by the imported name or an accessible module path. Nested groups,
module aliases, explicit roots, glob reexports and block-local imports use the
same source bindings. A grouped `self` leaf never imports a macro; for ordinary
names it binds the item in each visible namespace, and a `self` segment
inside a path stays transparent, as before (both are valvalia extensions).
Private, parent, crate and ancestor-restricted visibility apply at every path
component; a reexport cannot widen the imported binding. A nonexported textual
macro can be reexported within its crate; public reexports require an exported
macro or an already-public macro binding.

The unqualified right-hand side of a macro reexport selects the textual
definition visible at that use declaration. The resulting path binding is
hoisted, so earlier calls may use it. Textual definitions keep source order and
win over imported macros in the same lexical scope. A closer import of a
different definition conflicts with inherited textual scope. Ordinary imports
do not leak unqualified names into child modules; exported path names live at
the defining crate root. Distinct glob candidates are ambiguous on use, identical
definitions reached through multiple globs agree, and duplicate explicit macro
imports refuse even when unused. Aliases preserve the original definition's
syntax context and `$crate`; free helper macros still resolve in the caller's
namespace. Macro, value and type imports are checked independently.

Expansion rechecks selected definitions after all generated uses are present;
a later generated import cannot silently change an earlier expansion. It does
not defer an initially unresolved call to await a future producer. Built-in
macro spellings remain reserved, including import aliases. Exact input and
expansion replay retain use paths, type-only leaves, visibility and structural
block owners; malformed module/block ancestry refuses before lookup. Diagnostic
partial-item planning keeps its existing external/nested producer and exact
import-replay boundaries. None of these source bindings adds IR authority.

Bare `module_path!()` produces a static string for its expansion destination,
including modules created by declarative output and the destination of forwarded
expression, block and token-tree captures. The first component is the selected
root file's stem with hyphens changed to underscores, matching Rust's default
crate naming; provider-owned code uses the declared provider crate name, and
library-owned code uses `std`. Provider aliases and internal lookup names never
appear. Nested provider macros still use the consumer's destination. Empty
parentheses, brackets and braces are accepted; arguments, generic qualifiers and
qualified builtin names are refused. Lowering is an ordinary string expression,
with unchanged token-origin replay and independent IR checking. A checked module
rename that changes this observable string refuses with `E_EDIT_MEANING`, also
inside a mixed transaction. Body replacements reparse in their actual module.

Bare `file!()` produces the selected source path at the invocation, and `line!()`
produces its one-based line as `u32`. Nested provider templates use their consumer's
invocation; forwarded expression/block/token-tree captures retain their authored
caller span. External-module code uses that module's source, and provider-owned
functions use the provider source. Relative and absolute spelling follow the
selected source path; `--source-dir` joins the selected root and file. Diagnostic
path mounting cannot turn a caller into the provider's definition location.
Empty parentheses, brackets and braces work; arguments and qualifiers refuse.
File paths materialize after source selection as ordinary checked-IR text; line
numbers use ordinary integer constants. Parser-time literal consumers such as
`format!(file!())`, `concat!(file!())` and include-file arguments remain unsupported;
file! works as a value, constant or ordinary formatting argument. Source units supply
physical source paths from their authenticated manifest while retaining virtual
projection identities; imported generic bodies keep their defining source path.
Meaning-preserving renames and moves check observable path/line values; explicit
body replacements may change them. All candidates revalidate exact macro origins.

A compiler invocation selects a declarative provider with
`--source-dir DIR --macro-provider CRATE:ALIAS=PATH`. Each selector names a
separate relative `.vva` root beneath DIR and loads its declared modules through
the source directory capability. Selected crate names, consumer aliases and roots
are unique. Selection exposes exported macros as `ALIAS::NAME!` or
`::ALIAS::NAME!` in the consumer's external prelude; it never imports them
unqualified or discovers dependencies implicitly.

A provider gets its own external aliases through repeatable
`--macro-provider-dependency OWNER:ALIAS=CRATE` options. OWNER and CRATE name
already selected providers. ALIAS belongs only to OWNER, independently of the
consumer aliases and of other providers' aliases. For example,
`--macro-provider-dependency facade:tokens=atoms` lets the selected facade use
`tokens::name!` from the selected atoms root. Options may precede the root
selectors. The complete graph is validated before any source read: every endpoint
must be selected, each owner's aliases must be unique, and self-edges and cycles
refuse. Source loading and authenticated replay apply the same validation as the
CLI. The graph is explicit source input and participates in request/reuse identity.

An optional authored private crate-root declaration can use
`extern crate CRATE as ALIAS;` or `extern crate ALIAS;` for its selected binding.
The final alias must equal that binding's alias. The Rust control passes the
authored external name as its `--extern` key; a crate's metadata name alone is
not an additional external-prelude binding. A declaration creates a private
crate-root module binding, so `crate::ALIAS::name!` and `self::ALIAS::name!`
work within that crate and retain ordinary privacy across crates.
`#[macro_use]` additionally supplies unqualified macros after ordinary local
macro bindings. Its bindings are visible within the importing crate, including
its descendant modules, and the later declaration wins between competing
macro-use imports. They can be imported privately or with crate visibility, but
cannot be publicly reexported by an unqualified name. An explicit qualified
`pub use ALIAS::name;` can reexport an exported macro. The macro-use prelude by
itself does not create a `$crate::name!` member.

Consumer declaration failure still suppresses that selected root's source reads,
even after a later matching declaration. Provider-owned declaration state belongs
to its referring dependency edge; failure does not change another owner's edge
or the target's crate identity. Public extern declarations, submodule extern
bindings, selective `macro_use(name)`, and macro-generated extern declarations
remain explicit boundaries. Structural validation requires the exact root-module source owner (a root file
or a selected include at that root) and an extent within that file's byte length. Exact byte replay
also authenticates declarations, selected edges and unused loaded input.

Ordinary named macro imports and reexports preserve the original definition.
`$crate` names that defining crate through any reexport chain and obeys privacy.
Unqualified helpers and plain external paths in a macro template retain caller
lookup; selecting a provider dependency does not inject its helpers at a later
consumer invocation. The parser and resolver share each owner's alias selection.
Authored local type/module bindings and generic parameters retain their ordinary
precedence. Relative external aliases colliding with glob-imported or generated
bindings are refused until their expansion-context distinction is represented;
explicit absolute or `crate::` paths disambiguate those cases. Built-in macro
names remain reserved.

Provider selection, expansion, checked admission and execution are separate.
Ordinary qualified paths traverse the selected root's existing declarations with
the same type/value namespaces, visibility, generic rules and checked IR as local
modules. Direct-root globs, public re-export chains, aliases of real submodules,
and accessible ordinary twins of imported macros use that same traversal.
Private ordinary twins remain absent when an exported macro alone is visible.
Provider-owned paths use only that owner's selected dependency aliases; a
consumer alias cannot supply an unselected dependency. Authored private extern
bindings also support ordinary `crate::ALIAS`, root `self::ALIAS` and
`super::ALIAS` reaching the root, with their usual crate-local visibility.

Imports are hoisted: a later strong type/module alias is resolved before an
external fallback can populate dependent imports or globs. Otherwise an early
glob could retain names from the wrong module. Explicit absolute paths select the
external input even when a local alias has the same spelling. Failed authored
extern bindings remain unavailable. After ordinary local/generic shadowing,
an ordinary path selecting a provider alias that collides with an intrinsic
or implicit prelude type or crate (such as `core`, `u8`, `Vec`, or `Option`)
is refused with E_MACRO_PROVIDER, including root and nested globs. Macro
selection remains separate. Other selected aliases never fall through to a
primitive or standard-library member when that provider member is missing.

An entire selected root has no authored Module declaration to import under a new
ordinary alias; `use ALIAS as other` and grouped `self` variants remain located
refusals. Renaming a provider submodule onto that same external alias also remains
an unresolved-import boundary; choose a different alias. Weak/glob/generated
alias collisions retain the preceding explicit boundary. Partial-item replay
still requires exact selected inputs and lookup reads; mounted scope names alone
do not supply a provider selection or admit a provider-dependent item.

Generated `$crate` paths can reach checked ordinary items in their defining
crate. The crate name and alias `std` remain reserved on every selected root and
dependency edge because this interface does not replace the implicit standard
crate or prelude. Source selection never runs build scripts or reads an ambient
`OUT_DIR`; unsafe operations, unchecked cells and ambient effects keep
their existing refusals.

Use these selectors with source `check`, `build` without `--index`, `run`,
`ir`, `authority` or `residual`. Every selected source and expanded call still
undergoes ordinary diagnostics, checked IR admission and capability checking.

### Selected generated provider sources

Select every generated source file individually with repeatable
`--macro-provider-generated OWNER=PATH`, where OWNER is an already selected
crate name and PATH is a canonical relative path beneath `--source-dir`.
Select compile-time path-expression values with repeatable
`--macro-provider-env OWNER:NAME=VALUE`. An environment value grants no file
or directory access, and no host environment is consulted. For example, a root
at `atoms/lib.vva` can use these explicit inputs:

```text
--macro-provider atoms:front=atoms/lib.vva
--macro-provider-generated atoms=generated/atoms.rs
--macro-provider-env atoms:OUT_DIR=../generated
```

An authored item-position `include!(concat!(env!("OUT_DIR"), "/atoms.rs"));`
then reads precisely `generated/atoms.rs`. `OUT_DIR` has no special semantics:
`env!` reads the selected value for its literal name. The path expression can
be a string literal, a selected `env!`, or recursive `concat!` of strings,
characters and those expressions, with ordinary macro delimiters and optional
trailing commas. Relative paths resolve against the including source file;
lexical normalization must lead to one of that provider's selected files.
Absolute or escaping paths, missing selections, missing values, unreadable files,
invalid UTF-8 and active include cycles refuse with located diagnostics.
Duplicate or malformed selections refuse before any source read. Option order
does not affect which selected owner receives a file or environment value.

Each include site has its own source-file identity, byte length and retained exact
bytes, even when two sites select one physical file. Its source spans remain in
the included file, its scope remains the include site's module, and its defining
crate remains the selected provider. This preserves `file!`, `line!`,
`module_path!`, exported-macro identity and `$crate`. Textual lookup compares
include-anchor ancestry without rewriting source spans. Rust's ambiguity between
a later included definition and a competing outer textual definition is retained;
internal use and later authored shadowing follow their ordinary scopes.

Replay validates the include graph before lexical traversal and binds every loaded
provider file to one module or include site. Byte-authenticated replay reconstructs
the source program and rejects changed generated bytes, including unused comments.
Include and nested path bindings are rechecked after declarative imports expand,
and standalone replay enforces that same check. Stored requests bind both file
and environment selections; input-byte changes invalidate reuse. No selection makes
ordinary provider items, traits, coherence, borrows or effects checked merely
because their source could be parsed.

An authored declarative macro named `include` retains its existing binding.
Shadowed `env/concat` path macros, other path-expression producers, expression
or statement includes, includes emitted by declarative expansion, and external
`mod` declarations inside an included source remain explicit implementation
boundaries. Inline modules and recursively selected item includes are supported.
An include outside a selected provider is a source-input policy refusal; Rust has
no equivalent selection policy. Existing literal `include_str!/include_bytes!`
behavior is unchanged.

### Declarative expansion positions

Statement invocations splice their output directly into the destination block;
they create no implicit scope. Empty output is valid there. A trailing invocation
semicolon discards the final value; without one, a final expression becomes the
block tail only at a terminal destination. Nested invocations inherit these rules.
Brace-delimited invocations end a statement unless followed by `.` or `?`, so
`call!{} - value` begins a separate unary-minus expression. Non-brace calls need a
semicolon as statements or parse as a single tail expression. Expression-only
positions reject empty or statement-list output with `E_MACRO_EXPANSION`.
Expansion walks live syntax depth first, left to right, through one shared normal
and replay traversal. Captured binders obey ordinary shadowing, block imports
cover the destination block, and ownership, views and cleanup retain their ordinary
rules.

An inherent or trait implementation can invoke declarative macros in member
position. The output may contain methods, associated constants, associated
types, nested member invocations or no members. The implementation's ordinary
rules govern which members are legal, duplicate names, trait conformance,
visibility, and the meanings of `Self` and receiver parameters. A brace-delimited
call ends at its closing brace. Parenthesized and bracketed calls require a
semicolon. Expansion preserves order within each member kind and uses the
ordinary method and associated-item parser. Failed member output rolls back
that invocation's syntax and provenance. Exact replay binds the authored
invocation to its implementation and reproduces its destination member lists. Partial checking
requires a complete expansion context to replay an implementation that uses
member macros. Inherent member names introduced by expansion must be unique
on overlapping receiver types. The overlap check uses receiver types and
implicit sizedness. Additional bounds can leave a conservative refusal.

A declarative item invocation can emit private `macro_rules!` definitions in
its destination module. A definition takes effect at its position in the
transcribed output. Later output and authored syntax can invoke it, including
in child modules declared after the definition. Two definitions emitted by one
expansion shadow in order. If the latest generated definition competes with
one from outside its expansion, a use outside that expansion reports ambiguity.
A later authored definition can shadow a generated one.

The outer invocation can forward transparent captures into a definition and use
a captured dollar token to write the inner matcher's metavariables and
repetitions. The inner matcher uses ordinary rule validation, hygiene and
fragment parsing. A malformed inner rule rolls back the producing invocation,
including preceding definitions and ordinary items in the same output. Replay
recreates the definition, its output position and each selection from authored
tokens. A generated `$crate` retains the crate of its keyword token, including
when a provider supplies that keyword and the consumer supplies the dollar.
Queries attribute a generated definition to its producing expansion. Partial checking
requires a complete producer closure before selecting a generated definition.
Replayed imports compare the exact source expansion and its output offset across
lexical projections that assign different internal expansion indices.

Pattern invocations expand as exactly one complete pattern, including in match
arms, `matches!`, let/let-else, if-let, while-let, for loops, and function or
closure parameters. Tuple, named-field, enum, slice, reference, `@` binding and
or-pattern children use the same expansion traversal and active-invocation
recursion check. An expansion may supply tuple/slice `..`; ordinary typed
placement checks still apply. Empty output, trailing syntax and invalid
expression-to-pattern materializations refuse. Unknown or unavailable providers
have `E_UNSUPPORTED_MACRO` at the invocation, with failed attempts rolled back.
Inactive cfg/cfg_attr carriers do not retain invocations or capture materializations.

Parameter patterns retain header lookup scope and are bound before body imports;
a body import can hide a parameter without changing its declaration pattern.
Bodyless signatures allow expanded immutable single bindings or wildcards.
Let-else waits for expanded bindings before constructing its success tuple,
preserving reference modes and mutability. Array/slice patterns test length before
indexing, and `@` tests its subpattern before binding the complete value. Bound
slice rests such as `middle @ ..` retain a located unsupported boundary.
Indexed elements retain ordinary borrowing checks: moving a non-Copy array
element and simultaneous mutable index bindings remain conservative refusals.
Constant path patterns admit module constants with scalar literal initializers,
including negative integers and floats, and require their declared type; associated and computed constant patterns
retain explicit unsupported diagnostics.

Pattern aliases, capture materializations, function patterns and let-else exports
are authenticated by exact source and expansion replay. A macro-free program
cannot carry synthetic pattern-export records. Generated query identities
include nested and participating export dependencies. Exact caller-authored
binding tokens passed through `ident` or `pat` can be renamed when every role and
reference has complete, stable evidence. Template bindings, duplicated or mixed
roles, and changes to macro selection or another reference refuse without
publishing files. Parameter ownership is recorded separately from lexical lookup.

The current fragment set is deliberate. Other fragment kinds, procedural
macros, block-local macro definitions, generated macro exports, opaque outer
captures inside generated definitions, selective `macro_use`
imports, attributes on invocations, and expansion that discovers external
source modules have located refusals. Built-in macro names remain reserved.
Direct macro invocations in type positions remain unsupported. Captured types work in ordinary type positions,
qualified receivers and generic arguments. A captured path can supply type,
expression or pattern paths; an opaque type must be forwarded through a path
fragment and actually contain a path before it can do so. Path materialization
never retires a recorded type materialization. As in Rust, opaque starts commit
to path/block parsing or repetition ambiguity; invalid materializations do not
silently select a later arm. Opaque types cannot
directly become struct literals or trait bounds. `impl $t for Target` with a captured trait type
has a located unsupported diagnostic. Existing ordinary type and constant
expression boundaries still apply. Repetition heads must determine continuation without overlapping the
following matcher. Fragment ambiguity has a located diagnostic; pure literal
overlaps that Rust can disambiguate with its matcher automaton remain explicitly
unsupported. A repeated active invocation has a located recursion diagnostic;
ordinary allocation and representation rules govern expansion storage.

When expansion fails, source reports continue at independent invocation boundaries.
Each failed attempt rolls back its temporary syntax, generated items and capture
materializations, while the report retains its located error and blocked region.
Malformed definitions do not manufacture additional matcher errors at their calls.
Unused captures remain unexpanded during recovery, including their nested includes.
The partial tree retains the original refusal and is marked incomplete; it cannot
enter name resolution, checked lowering or an accepted semantic index.

The frontend delta-checkpoint format does not yet encode expansion dependency
and hygiene identities. Programs with actual macro expansions therefore receive
fresh frontend admission. Compiler-generated derive bodies use declaration
anchors and have no editable body slots. The checkpoint binds the complete
derive attributes and declaration bytes in the topology, including when several
derives share an anchor. Authenticated checked artifacts and source-unit
linkage retain their normal checks. Exact source replay binds destination and
textual scopes, structural block owners, statement positions and splice coordinates,
selected matcher rules, identifier roles, split-token origins and every fragment
materialization. Captured types belong to their expansion's generated syntax.
Queries expose those references; renaming a declaration with generated capture
references refuses rather than publishing an incomplete rewrite. Authored local
captures can be renamed only when every materialization is a complete value
reference to the same binding or parameter. The candidate must preserve selected
rules, capture topology and every caller reference target; mixed transactions
also check the rename-only subset. A failed proof produces a located
`E_EDIT_REFERENCES` and publishes no source or generation change. An authored
body may replace its type arguments through the checked edit path.
A macro definition or capture edit must reexpand the affected source before
its checked result can be published.
