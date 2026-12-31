#!/usr/bin/env bash
# The ordinary gate needs no cross toolchain. --run also requires Linux QEMU user mode.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
mode=${2:---emit-only}
case $mode in
    --emit-only) ;;
    --run|--programs|--conformance|--self-build)
        qemu=${VALVALIA_QEMU_AARCH64:-qemu-aarch64}
        if ! command -v "$qemu" >/dev/null && [[ -z ${VALVALIA_QEMU_AARCH64:-} ]]; then
            qemu=qemu-aarch64-static
        fi
        qemu=$(command -v "$qemu") || { echo 'set VALVALIA_QEMU_AARCH64 to a QEMU user executable' >&2; exit 1; }
        qemu=$(realpath "$qemu")
        ;;
    *) echo 'usage: aarch64-test.sh COMPILER [--emit-only|--run|--programs|--conformance|--self-build]' >&2; exit 2 ;;
esac
mkdir -p target
work=$(mktemp -d "$PWD/target/aarch64.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
if [[ $mode == --programs || $mode == --conformance ]]; then
    python3 -I -B "tests/fixtures/aarch64/${mode#--}.py" "$compiler" "$qemu" "$work"
    exit 0
fi
fail() { printf 'aarch64: %s\n' "$*" >&2; exit 1; }
hello=examples/hello.vva
arm=(--target aarch64-linux)
x86=(--target x86_64-linux)
for arch in x86_64 aarch64; do
    target=(--target "$arch-linux" --no-store)
    "$compiler" check "$hello" "${target[@]}"
    "$compiler" ir "$hello" "${target[@]}" -o "$work/$arch.vvair"
    "$compiler" build "$hello" "${target[@]}" -o "$work/$arch"
    # Decode all segments in file byte order, independently of the emitter.
    python3 -I - "$work/$arch" "$arch" <<'PY'
from pathlib import Path
from struct import unpack_from
import sys
data = Path(sys.argv[1]).read_bytes()
assert data[:7] == b'\x7fELF\2\1\1'
kind, machine, version, entry, off = unpack_from('<HHIQQ', data, 16)
assert (kind, machine, version) == (2, {'x86_64': 62, 'aarch64': 183}[sys.argv[2]], 1)
assert (entry, off) == (0x401000, 64)
stride, count = unpack_from('<HH', data, 54)
assert (stride, count) == (56, 3)
headers = [unpack_from('<II6Q', data, off + stride * i) for i in range(count)]
end = 0
for header, access in zip(headers[:2], (5, 6)):
    tag, flags, start, va, physical, size, mem, align = header
    assert tag == 1 and flags == access and start == end
    assert align == 4096 and start % align == 0 and va == physical == 0x400000 + start
    assert size > 0 and size == mem
    end += size
assert end == len(data)
assert headers[2] == (0x6474e551, 6, 0, 0, 0, 0, 0, 16)
assert headers[0][3] <= entry < headers[0][3] + headers[0][5]
if machine == 183:
    # mov x13, sp gives the internal stack its initial value.
    assert unpack_from('<I', data, entry - headers[0][3])[0] == 0x910003ed
PY
done
cmp "$work/x86_64.vvair" "$work/aarch64.vvair"
"$compiler" build "$hello" --no-store -o "$work/default"
cmp "$work/x86_64" "$work/default"
"$compiler" build "$work/x86_64.vvair" "${arm[@]}" --no-store -o "$work/from-ir"
cat > "$work/choice.vva" <<'VVA'
#[cfg(target_arch = "aarch64")] fn selected() -> i64 { 183i64 }
#[cfg(target_arch = "x86_64")] fn selected() -> i64 { 62i64 }
pub fn probe() -> i64 {
    assert_eq!(cfg!(target_arch = "aarch64"), selected() == 183i64);
    assert!(cfg!(all(target_os = "linux", target_pointer_width = "64", target_endian = "little")));
    selected()
}
VVA
for arch in aarch64 x86_64; do
    "$compiler" ir "$work/choice.vva" --entry probe --target "$arch-linux" --no-store -o "$work/choice.vvair"
    value=$("$compiler" run "$work/choice.vvair" --engine interpreter --no-store)
    expected=62
    if [[ $arch == aarch64 ]]; then expected=183; fi
    [[ $value == "$expected" ]] || fail "$arch cfg selected $value"
done
refuse() {
    local verb=$1
    shift
    if "$compiler" "$verb" "$hello" "$@" >"$work/out" 2>"$work/error"; then fail "accepted $verb $*"; fi
    grep -q E_USAGE "$work/error" || { cat "$work/error" >&2; fail "$verb $*"; }
    [[ ! -e $work/rejected ]] || fail 'published rejected image'
}
refuse build -o "$work/rejected" --target
refuse build -o "$work/rejected" --target unknown
refuse build -o "$work/rejected" --target x86_64-uefi "${arm[@]}"
refuse build -o "$work/rejected" "${arm[@]}" --target valvalia-user
refuse build -o "$work/rejected" "${x86[@]}" "${x86[@]}"
refuse build -o "$work/rejected" "${arm[@]}" "${x86[@]}"
refuse build -o "$work/rejected" "${arm[@]}" --profile
refuse build -o "$work/rejected" "${arm[@]}" --store "$work/store"
refuse run "${arm[@]}" --engine interpreter
refuse build -o "$work/rejected" "${arm[@]}" --index
refuse build -o "$work/rejected" "${arm[@]}" --roundtrip
refuse build -o "$work/rejected" "${arm[@]}" --image-key "$work/unused"
for grant in ForeignCommand NullDevice; do
    printf 'pub fn main(_cap: %s, _errors: Stderr) {}\n' "$grant" > "$work/grant.vva"
    arg=_cap
    if [[ $grant == ForeignCommand ]]; then arg=_cap=$work/unused; fi
    args=(build "$work/grant.vva" --no-store --grant "$arg" --grant _errors)
    "$compiler" "${args[@]}" "${x86[@]}" -o "$work/accepted"
    if "$compiler" "${args[@]}" "${arm[@]}" -o "$work/rejected" 2>"$work/error"; then
        fail "accepted $grant"
    fi
    grep -q 'E_TARGET child and foreign grants require x86_64-linux' "$work/error" ||
        { cat "$work/error" >&2; fail "$grant"; }
    [[ ! -e $work/rejected ]] || fail "published rejected $grant image"
done
echo 'ok Linux targets, checked IR, ELF entry, source selection and refusals'
if [[ $mode == --emit-only ]]; then
    "$compiler" build tests/fixtures/aarch64.vva "${arm[@]}" --no-store -o "$work/arithmetic"
    exit 0
fi

quiet_run() {
    local route=$1 rc=0
    shift
    "$@" > "$work/$route.out" 2> "$work/error" || rc=$?
    [[ $rc == 0 && ! -s $work/error ]] || {
        cat "$work/error" >&2
        fail "$route exited $rc or wrote stderr"
    }
}
compare_outputs() {
    local name=$1 source=$2
    shift 2
    "$compiler" ir "$source" --no-store -o "$work/case.vvair"
    quiet_run interpreter "$compiler" run "$work/case.vvair" "$@" --engine interpreter --no-store
    "$compiler" build "$work/case.vvair" "$@" "${x86[@]}" --no-store -o "$work/x86"
    "$compiler" build "$work/case.vvair" "$@" "${arm[@]}" --no-store -o "$work/arm"
    quiet_run x86 timeout --kill-after=5s 90 "$work/x86"
    quiet_run arm timeout --kill-after=5s 90 "$qemu" "$work/arm"
    cmp "$work/interpreter.out" "$work/x86.out"
    cmp "$work/interpreter.out" "$work/arm.out"
    echo "ok $name interpreter, x86-64 and AArch64"
}
printf 'Hello from valvalia.\n\000\377A\n' > "$work/expected"
quiet_run from-ir timeout --kill-after=5s 90 "$qemu" "$work/from-ir"
cmp "$work/expected" "$work/from-ir.out"
for name in hello antivalue difference surface synchronise; do
    compare_outputs "$name" "examples/$name.vva"
    if [[ $name == hello ]]; then cmp "$work/expected" "$work/arm.out"; fi
done
compare_outputs arithmetic-events tests/fixtures/aarch64.vva
mkdir -p "$work/dir/sub"
printf 'ok' > "$work/dir/sub/data"
ln -s sub "$work/dir/alias"
compare_outputs directory tests/fixtures/aarch64.vva --entry directory --grant root="$work/dir" --grant output
compare_outputs readiness tests/conformance/output/readiness.vva
compare_outputs paired-calls tests/fixtures/parallel/arms.vva --grant out --grant threads=2
# A width of two permits the serial fallback, with the same left trap winning.
pair=tests/fixtures/parallel/traps.vva
"$compiler" ir "$pair" --no-store -o "$work/parallel.vvair"
printf '%s:2: R0016 first arm\n' "$pair" > "$work/expected"
pair_args=("$work/parallel.vvair" --grant errors --grant threads=2 --no-store)
for arch in interpreter x86_64 aarch64; do
    if [[ $arch == interpreter ]]; then
        command=("$compiler" run "${pair_args[@]}" --engine interpreter)
    else
        "$compiler" build "${pair_args[@]}" --target "$arch-linux" -o "$work/paired"
        command=("$work/paired")
        if [[ $arch == aarch64 ]]; then command=("$qemu" "$work/paired"); fi
    fi
    status=0
    timeout --kill-after=5s 30 "${command[@]}" > "$work/out" 2> "$work/error" || status=$?
    [[ $status == 1 && ! -s $work/out ]] || fail "$arch paired trap status"
    cmp "$work/expected" "$work/error"
done
echo 'ok paired trap order and location on all three routes'
python3 -I -B tests/fixtures/aarch64/interactive.py "$compiler" "$qemu" "$work"
fixture=tests/fixtures/native-stack/helper_site.vva
calls=$(grep -n '// call$' "$fixture" |cut -d: -f1)
for arch in x86_64 aarch64; do
    driver=()
    if [[ $arch == aarch64 ]]; then driver=("$qemu"); fi
    named=0
    for bytes in 65536 69632 73728 77824; do
        "$compiler" build "$fixture" --stack-bytes "$bytes" --target "$arch-linux" --no-store -o "$work/trap"
        status=0
        timeout --kill-after=5s 30 "${driver[@]}" "$work/trap" > "$work/out" 2> "$work/error" || status=$?
        line=$(sed -n 's/^.*helper_site\.vva:\([0-9]*\):.* R0008 .*$/\1/p' "$work/error")
        [[ $status == 1 && ! -s $work/out && $line =~ ^[0-9]+$ && $line -gt 1 ]] ||
            { cat "$work/error" >&2; fail "$arch unlocated stack exhaustion at $bytes bytes"; }
        if grep -qx "$line" <<< "$calls"; then named=$((named + 1)); fi
    done
    ((named)) || fail "$arch stack traps never reached a host helper"
    echo "ok $arch located stack exhaustion, $named inside host helpers"
done
if [[ $mode == --run ]]; then exit 0; fi
build=(build src/main.vva --library-dir library --runtime-source library/runtime.vva
    --inline-limit 64 --stack-bytes 4294967296 --no-store "${arm[@]}")
"$compiler" "${build[@]}" -o "$work/compiler-arm"
"$qemu" "$work/compiler-arm" build "$hello" --no-store "${arm[@]}" -o "$work/rebuilt"
cmp "$work/aarch64" "$work/rebuilt"
"$qemu" "$work/compiler-arm" build "$hello" --no-store "${x86[@]}" -o "$work/rebuilt"
cmp "$work/x86_64" "$work/rebuilt"
mac=(build "$hello" --target aarch64-macos --no-store)
"$compiler" "${mac[@]}" -o "$work/hello.o"
"$qemu" "$work/compiler-arm" "${mac[@]}" -o "$work/rebuilt.o"
cmp "$work/hello.o" "$work/rebuilt.o"
echo 'ok identical macOS hello object from both Linux compiler hosts'
mac=(build tests/conformance/container_views/static_slice.vva --target aarch64-macos --no-store)
"$compiler" "${mac[@]}" -o "$work/slice.o"
"$qemu" "$work/compiler-arm" "${mac[@]}" -o "$work/rebuilt-slice.o"
cmp "$work/slice.o" "$work/rebuilt-slice.o"
echo 'ok identical macOS string slice object from both Linux compiler hosts'
"$qemu" "$work/compiler-arm" "${build[@]}" -o "$work/reproduced"
cmp "$work/compiler-arm" "$work/reproduced"
echo 'ok AArch64 compiler reproduces both hello images and itself'
for action in ir build; do
    bash tests/fixtures/aarch64/compiler.sh "$compiler" "$qemu" "$work/compiler-arm" "$work/compiler-$action" "$action"
done
