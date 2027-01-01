#!/usr/bin/env bash
# Inspect the generated object in the gate. The optional Linux ABI model
# additionally requires Clang, LLD (both drivers) and QEMU AArch64.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
mode=${2:---emit-only}
[[ ( $mode == --emit-only || $mode == --model ) && $# -le 2 || $mode == --bundle && $# == 3 ]] || {
    echo 'usage: macos-test.sh COMPILER [--emit-only|--model|--bundle NEW_DIRECTORY]' >&2
    exit 2
}
mkdir -p target
work=$(mktemp -d "$PWD/target/macos.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
mac=(--target aarch64-macos --no-store)
# A source-independent rejection must arrive before any target-specific
# grant, layout or encoding decision. Bind the entire diagnostic to check.
invalid=tests/conformance/empty_view/reject_uninitialized.vvair
if "$compiler" check "$invalid" --no-store 2> "$work/check-error"; then
    echo 'check accepted an uninitialized array borrow' >&2
    exit 1
fi
grep -q E_MOVE "$work/check-error" || { cat "$work/check-error" >&2; exit 1; }
for target in x86_64-linux aarch64-linux aarch64-macos; do
    if "$compiler" build "$invalid" --entry probe --no-store --target "$target" -o "$work/rejected" 2> "$work/error"; then
        echo "$target accepted an uninitialized array borrow" >&2
        exit 1
    fi
    [[ ! -e $work/rejected ]]
    cmp "$work/check-error" "$work/error"
done
echo 'ok identical checked IR refusal on all native targets'
"$compiler" build examples/hello.vva "${mac[@]}" -o "$work/hello.o"
[[ -s $work/hello.o && ! -x $work/hello.o ]]
python3 -I tools/macos-object.py "$work/hello.o"
cat tests/conformance/container_views/static_slice.vva > "$work/choice.vva"
cat >>"$work/choice.vva" <<'VVA'
#[cfg(target_os = "macos")] fn answer() -> i64 { 11i64 }
#[cfg(target_os = "linux")] fn answer() -> i64 { 0i64 }
pub fn file(mut world: World) { drop(world.temporary_file()); }
pub fn timed(mut world: World) { drop(world.clock().nanoseconds()); }
pub fn process(mut world: World) -> usize { drop(world.process()); 1usize }
pub fn indirect(world: World) -> usize {
    let f: &fn[world_process](World) -> usize = &process;
    f(world)
}
trait Probe {
    fn count(&self) -> usize;
    #[authority(world_process)]
    fn unused(&self, world: World) -> usize;
}
struct Item;
impl Probe for Item {
    fn count(&self) -> usize { 1usize }
    #[authority(world_process)]
    fn unused(&self, world: World) -> usize { process(world) }
}
pub fn witness() -> usize {
    let item: Box<dyn Probe> = Box::new(Item);
    item.count()
}
struct OnDrop { world: World }
impl Drop for OnDrop {
    fn drop(&mut self) { drop(self.world.process()); }
}
pub fn cleanup(world: World) { drop(OnDrop { world }); }
pub fn empty() {
    let files: Vec<File> = Vec::new();
    drop(files);
}
pub fn main(mut world: World) {
    assert!(cfg!(all(target_os = "macos", target_arch = "aarch64", target_family = "unix")));
    assert_eq!(answer(), 11i64);
    assert_eq!(probe(), 3usize);
    assert_eq!(NAMES[0], "ab");
    assert_eq!(NAMES[1], "c");
    let tiny = f64::from_bits(3u64);
    assert_eq!((tiny * 2.0).to_bits(), 6u64);
    world.stdout().write(b"ok macos\n");
}
VVA
"$compiler" ir "$work/choice.vva" "${mac[@]}" -o "$work/choice.vvair"
"$compiler" run "$work/choice.vvair" --engine interpreter --no-store > "$work/choice.out"
printf 'ok macos\n' |cmp - "$work/choice.out"
"$compiler" build "$work/choice.vva" "${mac[@]}"
[[ -s $work/choice.vva.o && ! -x $work/choice.vva.o ]]
"$compiler" build "$work/choice.vvair" "${mac[@]}" -o "$work/chosen.o"
cmp "$work/chosen.o" "$work/choice.vva.o"
python3 -I tools/macos-object.py "$work/choice.vva.o" --static-slice
refuse() {
    local code=$1
    shift
    if "$compiler" build "$@" "${mac[@]}" -o "$work/rejected" 2>"$work/error"; then
        echo "unexpected macOS acceptance for $*" >&2
        exit 1
    fi
    [[ ! -e $work/rejected ]]
    grep -q "$code" "$work/error" || { cat "$work/error" >&2; exit 1; }
}
refuse E_TARGET tests/fixtures/aarch64.vva
# The same checked program contains unused effects. main must have
# neither the unsupported operations nor the dormant clock import.
for op in world_file world_process clock_read; do
    grep -Eq " intrinsic [0-9]+ \"$op\"" "$work/choice.vvair"
done
grep -Eq ' bind [0-9]+ ' "$work/choice.vvair"
grep -Eq ' invoke [0-9]+ ' "$work/choice.vvair"
grep -Eq ' dyn-bind [0-9]+ ' "$work/choice.vvair"
for entry in process indirect witness cleanup; do
    refuse 'E_TARGET world_process unavailable' "$work/choice.vvair" --entry "$entry" --inline-limit 0
done
refuse E_TARGET "$work/choice.vvair" --entry file
refuse 'E_TARGET handle cleanup unavailable' "$work/choice.vvair" --entry empty
echo 'ok selected bodies, function items, witnesses, destructors and handle cleanup'
refuse E_USAGE examples/hello.vva --target aarch64-linux
refuse E_USAGE examples/hello.vva --profile
printf 'pub fn main(_stop: Stop, _errors: Stderr) {}\n' > "$work/stop.vva"
refuse E_TARGET "$work/stop.vva" --grant _stop --grant _errors
cat >"$work/effects.vva" <<'VVA'
pub fn main(mut args: Arguments, mut clock: Clock, mut entropy: Entropy, mut output: Stdout) {
    let options = args.args();
    let host = !options.is_empty() && options[0].as_slice() == b"host";
    let monotonic = clock.nanoseconds().unwrap();
    if !host { assert_eq!(monotonic, 3_000_000_031usize); }
    let seconds = clock.unix_seconds().unwrap();
    let nanos = clock.unix_nanoseconds();
    let mut empty = [0u8; 0];
    entropy.fill(&mut empty).unwrap();
    let mut bytes = [23u8; 519];
    let result = entropy.fill(&mut bytes[1..518]);
    if host {
        let _ = nanos.unwrap();
        assert!(clock.nanoseconds().unwrap() >= monotonic);
        result.unwrap();
        assert_eq!(bytes[0], 23u8);
        assert_eq!(bytes[518], 23u8);
    } else if !options.is_empty() {
        assert_eq!(seconds, -1i64);
        assert_eq!(nanos, Err(75i64));
        assert_eq!(result, Err(5i64));
    } else {
        assert_eq!(seconds, 17i64);
        assert_eq!(nanos.unwrap(), 17_000_000_099usize);
        result.unwrap();
        assert_eq!(bytes[0], 23u8);
        assert_eq!(bytes[518], 23u8);
        for i in 1usize..518usize { assert_eq!(bytes[i], 90u8); }
    }
    output.write(b"ok effects\n");
}
VVA
"$compiler" build "$work/effects.vva" "${mac[@]}" --grant args --grant clock --grant entropy --grant output -o "$work/effects.o"
echo 'ok macOS source selection, output mode and refusals'
if [[ $mode == --emit-only ]]; then exit 0; fi

grants=(--grant args --grant value=VALVALIA_SAMPLE --grant input --grant output --grant status)
"$compiler" build tests/fixtures/authority/command.vva "${mac[@]}" "${grants[@]}" -o "$work/command.o"
source=tests/fixtures/runtime_pressure.vva
"$compiler" build "$source" "${mac[@]}" -o "$work/heap.o"
"$compiler" build "$source" "${mac[@]}" --stack-bytes 65536 -o "$work/stack.o"

if [[ $mode == --bundle ]]; then
    mkdir -- "$3"
    cp -- tools/macos-smoke.sh "$work"/{hello,choice.vva,command,effects,heap,stack}.o "$3/"
    (cd -- "$3" && sha256sum macos-smoke.sh *.o > SHA256SUMS)
    echo "prepared six arm64 objects for macOS in $3"
    exit 0
fi

qemu=${VALVALIA_QEMU_AARCH64:-qemu-aarch64}
if ! command -v "$qemu" >/dev/null && [[ -z ${VALVALIA_QEMU_AARCH64:-} ]]; then qemu=qemu-aarch64-static; fi
qemu=$(command -v "$qemu") || { echo 'set VALVALIA_QEMU_AARCH64 to a QEMU user executable' >&2; exit 1; }
tools=$PWD/tools
# An explicit list of allowed imports. It supplies no implementation.
cat > "$work/libSystem.tbd" <<'TBD'
--- !tapi-tbd
tbd-version: 4
targets: [ arm64-macos ]
install-name: '/usr/lib/libSystem.B.dylib'
exports:
  - targets: [ arm64-macos ]
    symbols: [ dyld_stub_binder, _signal, _write, _read, __exit, _mmap, _mprotect, _munmap, ___error, _clock_gettime, _getentropy ]
...
TBD
model() {
    local extra=""
    if [[ $1 == effects.o ]]; then extra=--effects; fi
    bash "$tools/macos-model.sh" "$work" "$1" "$extra" "${2:-}"
}
link_guest() { model "$1"; }
run_guest() { timeout --kill-after=5s 90 "$qemu" "$work/model" "$@"; }
source "$tools/macos-smoke.sh"
smoke
printf 'Hello from valvalia.\n\000\377A\n' > "$work/expected"
model hello.o FIRST_GUARD_FAILS
observe 0
cmp "$work/expected" "$work/out"
[[ ! -s $work/error ]]
for fault in REFUSE_STACK REFUSE_ROLLBACK; do
    model hello.o "$fault"
    observe 1
    [[ ! -s $work/out ]]
    printf 'examples/hello.vva:1: R0008 stack exhausted\n' |cmp - "$work/error"
done
model hello.o REFUSE_STDOUT
observe 1
[[ ! -s $work/out ]]
printf 'examples/hello.vva:3: R0007 Stdout 1 write: EAGAIN (35)\n' |cmp - "$work/error"
model hello.o REFUSE_SIGNAL
observe 1
[[ ! -s $work/out ]]
printf 'examples/hello.vva:1: R0007 Runtime SIGPIPE signal: EINVAL (22)\n' |cmp - "$work/error"
model heap.o REFUSE_REMAP
observe 1
[[ ! -s $work/out ]]
printf 'library/runtime.vva:13: R0006 heap allocation failed\n' |cmp - "$work/error"
echo 'ok modeled guard rollback, allocation refusal, stack and host traps'

for fault in '' EFFECT_ERRORS; do
    model effects.o "$fault"
    test_args=()
    if [[ -n $fault ]]; then test_args+=(errors); fi
    observe 0 "${test_args[@]}"
    printf 'ok effects\n' |cmp - "$work/out"
    [[ ! -s $work/error ]]
done
echo 'ok modeled clocks, entropy chunks, boundary bytes and injected errors'

"$compiler" ir src/closed_semantics.vva --no-store -o "$work/closed.vvair"
"$compiler" build "$work/closed.vvair" "${mac[@]}" -o "$work/closed.o"
model closed.o
observe 0
[[ ! -s $work/out && ! -s $work/error ]]
echo 'ok closed compiler checks with unused file and process helpers'

python3 -I -B tests/fixtures/aarch64/macos.py "$compiler" "$qemu" "$work"
