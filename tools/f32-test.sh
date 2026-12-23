#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 1 ]] || { printf 'usage: %s COMPILER\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
mkdir -p target
work=$(mktemp -d "$PWD/target/f32-test.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
for mode in off on; do
    "$compiler" test tests/conformance/f32 --library-dir library --debug-assertions "$mode" --jobs 1 --no-store
done
"$compiler" test tests/fixtures/f32/ir --jobs 1 --no-store

# Report no CPUID leaves in temporary ELF copies. Preserve each conditional
# branch and put UD2 at vector entry so a missed fallback cannot pass by parity.
force_scalar() {
    perl -0777 -e '
        my $expected = shift;
        my $image = <>;
        my $leaf = pack("H*", "b8000000000fa2ba070000004839d00f82");
        my $guard = pack("H*", "498b8424e800000085c00f84");
        my $probes = $image =~ s/\Q$leaf\E/substr($leaf,0,5)."\x31\xc0".substr($leaf,7)/ge;
        die "expected one SIMD startup probe\n" unless $probes == 1;
        my $count = $image =~ s/(\Q$guard\E.{4})../$1\x0f\x0b/gs;
        die "unexpected SIMD guard count, wanted $expected\n" unless $count == $expected;
        print $image;
    ' "$2" "$1" > "$1.scalar"
    chmod +x "$1.scalar"
}

oracle=(tests/fixtures/f32/simd-oracle.vva --grant output --no-store)
"$compiler" build "${oracle[@]}" -o "$work/oracle"
force_scalar "$work/oracle" 3
"$work/oracle" > "$work/native.bits"
"$work/oracle.scalar" > "$work/scalar.bits"
"$compiler" run "${oracle[@]}" --engine interpreter > "$work/interpreter.bits"
[[ $(wc -c < "$work/interpreter.bits") == $((65536 * 4 + 8704 * 6)) ]]
cmp "$work/interpreter.bits" "$work/native.bits"
cmp "$work/interpreter.bits" "$work/scalar.bits"
# Independent binary16 and libm fmaf results from tools/simd-witness.py.
printf "%s  %s\n" 86632139ceb7670b3d4cfc28d849ffacfec13ee0f08dee4cce79c4fae8ce4092 "$work/interpreter.bits" | sha256sum -c --status

# The byte oracle covers half dot, FMA and narrowing. Exercise all eight
# fallbacks, including full f32 dot and the unequal-prefix cases, as well.
# Inlining small bodies copies their selectors, so the image holds 28.
"$compiler" build tests/conformance/f32/simd.vva --no-store -o "$work/prefixes"
force_scalar "$work/prefixes" 28
"$work/prefixes.scalar"
printf 'ok SIMD 314368 bytes on interpreter, native and forced scalar, 28 scalar selectors\n'

# The same emitted IR feeds the interpreter and Linux ELF. The scalar
# reference and both per-call block count digests come from simd-witness.py.
"$compiler" ir tests/fixtures/f32/byte-dots.vva -o "$work/bytes.vvair" --no-store
dots=("$work/bytes.vvair" --grant output --no-store)
"$compiler" build "${dots[@]}" -o "$work/dots"
"$work/dots" > "$work/dots.native"
"$compiler" run "${dots[@]}" --engine interpreter > "$work/dots.interpreter"
cmp "$work/dots.native" "$work/dots.interpreter"
[[ $(wc -c < "$work/dots.native") == 524640 ]]
printf "%s  %s\n" 00682655352aef60c79dc6a77ff1559fe6179b92bf6151ea2d857b8376f212e4 "$work/dots.native" | sha256sum -c --status

# Replace only PMADDWD, after matching the loads and both widening shifts.
# PCMPEQD contributes -4 per selected block and PXOR zero for the other
# width. Keep the horizontal reduction and scalar tail in each result.
for width in 4 8; do
    perl -0777 -e '
        my $width = shift;
        my $image = <>;
        for my $size (4, 8) {
            my $load = $size == 4 ? "66410f6e" : "f3410f7e";
            my $mark = pack("H*", $size == $width ? "660f76c9" : "660fefc9");
            for my $shift ("d1", "e1") {
                my $prefix = pack("H*", $load."08".$load."11"."660f60c9660f60d2660f71".$shift."08660f71e208");
                my $n = $image =~ s/(\Q$prefix\E)\x66\x0f\xf5\xca(?=\x66\x0f\xfe\xc1)/$1$mark/g;
                die "expected one $size byte block for shift $shift\n" unless $n == 1;
            }
        }
        print $image;
    ' "$width" "$work/dots" > "$work/marked"
    chmod +x "$work/marked"
    "$work/marked" > "$work/counts"
    digest=e888b4b485acf44cf53f8b7bcf52ccecb4deeb447611fe1470870fe09276cccd
    if [[ $width == 8 ]]; then digest=3d618c7bf0a3a34f258a0f101b2bd23d5f880c8643670807864e01dc57df950b; fi
    printf "%s  %s\n" "$digest" "$work/counts" | sha256sum -c --status
done
printf 'ok byte dots 131160 results, 131114 four-byte and 114264 eight-byte blocks\n'

# Start from working emitted IR. Independently check destination exclusivity,
# lane width and arity in the checker and raw interpreter.
"$compiler" ir tests/conformance/f32/simd.vva -o "$work/dense.vvair" --no-store
while IFS='|' read -r source original changed reason; do
    sed "s/$original/$changed/" "$work/$source.vvair" > "$work/mutant.vvair"
    ! cmp -s "$work/$source.vvair" "$work/mutant.vvair" || exit 1
    for engine in checked unchecked; do
        flags=()
        if [[ $source == bytes ]]; then flags+=(--grant output); fi
        expected='E_TYPE invalid intrinsic or signature'
        if [[ $engine == unchecked ]]; then
            flags+=(--unchecked-ir)
            expected="M_INVALID_IR invalid dense operation $reason"
        fi
        status=0
        "$compiler" run "$work/mutant.vvair" --engine interpreter "${flags[@]}" --no-store \
            > "$work/output" 2> "$work/error" || status=$?
        if [[ $status != 1 || -s $work/output ]] || ! grep -Fq "$expected" "$work/error"; then
            printf 'unexpected %s verdict for %s\n' "$engine" "$changed" >&2
            cat "$work/error" >&2
            exit 1
        fi
    done
done <<'MUTANTS'
dense|intrinsic 2 "f32_add" 0 1|intrinsic 2 "f32_add" 1 0|view
dense|intrinsic 2 "f32_dot" 0 1|intrinsic 2 "f32_dot_f16" 0 1|view
dense|intrinsic 3 "f32_fma" 0 1 2|intrinsic 3 "f32_fma" 0 1|signature
bytes|intrinsic 2 "i32_dot_u8_i8" 0 1|intrinsic 2 "i32_dot_i8_i8" 0 1|view
bytes|intrinsic 2 "i32_dot_u8_i8" 0 1|intrinsic 2 "i32_dot_i8_i8" 1 0|view
bytes|intrinsic 2 "i32_dot_i8_i8" 0 1|intrinsic 2 "i32_dot_u8_i8" 0 1|view
bytes|intrinsic 2 "i32_dot_i8_i8" 0 1|intrinsic 2 "i32_dot_i8_i8" 0|signature
dense|intrinsic 2 "f32_dot" 0 1|intrinsic 2 "i32_dot_u8_i8" 0 1|signature
MUTANTS

for input in tests/fixtures/f32/ir/reject-*.vvair; do
    case "${input##*/}" in
        reject-bit-width.vvair) reason='floating bitcast signature differs' ;;
        reject-nan.vvair) reason='NaN literal must use the canonical representation' ;;
        reject-width.vvair) reason='float bit pattern exceeds f32 width' ;;
        *) exit 1 ;;
    esac
    status=0
    "$compiler" run "$input" --unchecked-ir --engine interpreter --no-store \
        > "$work/unchecked.out" 2> "$work/unchecked.err" || status=$?
    [[ $status == 1 && ! -s $work/unchecked.out ]]
    grep -Fq "M_INVALID_IR $reason" "$work/unchecked.err"
done

# The interpreter validates every store against the declared type. Scalar bits
# take their own path there (src/interpreter.vva valid_bits), so each scalar
# kind needs a refused out-of-range store and an accepted edge twin.
while read -r name ty value; do
    cat > "$work/$name.vvair" <<IR
valvalia-ir 1
type "()" unit
type bool bool
type u8 int 8 unsigned
type char char
type i8 int 8 signed
type i64 int 64 signed
type f32 f32
fn main 0 5
local stored $ty let
local result 5 let
@1 int 0 $value
@2 drop 0
@3 int 1 7
@4 return 1
endfn
IR
    status=0
    "$compiler" run "$work/$name.vvair" --unchecked-ir --engine interpreter --no-store \
        > "$work/store.out" 2> "$work/store.err" || status=$?
    case $name in
        reject-*)
            [[ $status == 1 && ! -s $work/store.out ]] &&
                grep -Fxq "$work/$name.vvair:12: M_INVALID_IR value does not inhabit its declared type" "$work/store.err" ||
                { printf 'f32-test: scalar store %s was not refused as invalid\n' "$name" >&2; cat "$work/store.err" >&2; exit 1; } ;;
        *)
            [[ $status == 0 && $(< "$work/store.out") == 7 ]] ||
                { printf 'f32-test: scalar store %s was not accepted\n' "$name" >&2; cat "$work/store.err" >&2; exit 1; } ;;
    esac
done <<'CASES'
reject-bool 1 2
accept-bool 1 1
reject-u8 2 256
accept-u8 2 255
reject-char 3 55296
accept-char 3 1114111
reject-i8 4 128
accept-i8 4 127
reject-f32 6 4294967296
accept-f32 6 4294967295
CASES

mkdir "$work/src" "$work/store"
head -c 32 /dev/urandom > "$work/key"
cat > "$work/src/units.vva" <<'SOURCE'
const UNITS: &[&str] = &["base=base.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=base"];
const ENTRY: &str = "app::main";
SOURCE
cat > "$work/src/base.vva" <<'SOURCE'
pub struct Packet { pub before: u8, pub value: f32, pub after: u8 }
pub fn filter(input: Packet) -> Packet {
    let ones = [1.0f32; 8];
    assert!(std::simd::f32_dot(&ones[..], &ones[..]) == 8.0);
    let bytes = [255u8; 13];
    let neg = [-128i8; 13];
    assert!(std::simd::i32_dot_u8_i8(&bytes[..], &neg[..]) == -424320);
    assert!(std::simd::i32_dot_i8_i8(&neg[..], &neg[..]) == 212992);
    input
}
pub fn replace(value: &mut f32, replacement: f32) { *value = replacement; }
SOURCE
cat > "$work/src/app.vva" <<'SOURCE'
use crate::base::{Packet, filter, replace};
pub fn main(mut out: Stdout) -> f32 {
    let mut packet = filter(Packet { before: 1, value: 1.0, after: 2 });
    replace(&mut packet.value, f32::from_bits(0xffa04020));
    out.write(format!("{:08x} {} {}\n", packet.value.to_bits(), packet.before, packet.after).as_bytes());
    packet.value
}
SOURCE
printf 'ffa04020 1 2\n' > "$work/expected"
for phase in cold warm; do
    "$compiler" build-units units.vva --source-dir "$work/src" --library-dir library \
        --store "$work/store" --store-key "$work/key" --grant out -o "$work/$phase" > "$work/$phase.stats"
    "$work/$phase" > "$work/$phase.out"
    cmp "$work/expected" "$work/$phase.out"
done
cmp "$work/cold" "$work/warm"
# Check the probe also survives the authenticated object and unit linker.
force_scalar "$work/warm" 1
"$work/warm.scalar" > "$work/warm.scalar.out"
cmp "$work/expected" "$work/warm.scalar.out"
grep -Fq 'checked=2 reused=0' "$work/cold.stats"
grep -Fq 'checked=0 reused=2' "$work/warm.stats"
printf 'ok f32 checked IR, scalar store validation and authenticated unit storage\n'
