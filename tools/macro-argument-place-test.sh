#!/usr/bin/env bash
# Items whose tokens come from macro arguments in another order can be indexed, queried and edited.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
library="$PWD/library"
mkdir -p target
fixture=$(mktemp -d "$PWD/target/macro-place.XXXXXX")
trap 'rm -rf -- "$fixture"' EXIT
umask 077
head -c 32 /dev/urandom > "$fixture/key"
fail() { printf 'macro-argument-place: %s\n' "$*" >&2; exit 1; }
mkdir -p "$fixture/shapes/store" "$fixture/regex/store"
cat > "$fixture/shapes/main.vva" <<'SOURCE'
// The body opens where the macro call starts, before the qualifiers.
macro_rules! quality { ([$($q:tt)*]) => { $($q)* fn first(n: usize) -> usize { n } }; }
quality! { [pub const] }
// The body is an argument before the qualifiers.
macro_rules! swapped { ($b:block [$($q:tt)*]) => { $($q)* fn second() -> usize $b }; }
swapped! { { 4usize } [pub const] }
// The type is an argument before the name.
macro_rules! parameter { ($t:ty, $n:ident) => { pub fn third($n: $t) -> $t { $n } }; }
parameter! { usize, n }
macro_rules! field { ($t:ty, $n:ident) => { pub struct Pair { $n: $t } }; }
field! { usize, left }
// Bindings and calls inside a body, and a macro that calls a macro.
macro_rules! inside { ($b:expr, $a:expr) => {{ let x = $a - $b; second() + x }}; }
macro_rules! outer { ($t:ty, [$($q:tt)*], $n:ident) => { parameter_named! { $t, [$($q)*], $n } }; }
macro_rules! parameter_named { ($t:ty, [$($q:tt)*], $n:ident) => { $($q)* fn $n(value: $t) -> $t { value } }; }
outer! { usize, [pub const], fourth }
pub fn total(n: usize) -> usize { first(n) + second() + third(n) + Pair { left: n }.left + inside!(1usize, n) + fourth(n) }
pub fn main(mut world: World) { let mut out = world.stdout(); if total(2) == 17 { out.write(b"17\n"); } }
SOURCE
cat > "$fixture/regex/main.vva" <<'SOURCE'
pub fn total(text: &str) -> usize { std::regex::Regex::new("(a)b").unwrap().find(text).unwrap().start() }
pub fn main(mut world: World) { let mut out = world.stdout(); if total("0123456789abcdefgab") == 10 { out.write(b"17\n"); } }
SOURCE
check() {
    cd "$fixture/$1"
    local common=(main.vva --source-dir . --library-dir "$library")
    local kept=(--store store --store-key "$fixture/key")
    "$compiler" build "${common[@]}" "${kept[@]}" --index -o indexed > log 2>&1 || { cat log >&2; fail "$1: index"; }
    "$compiler" build "${common[@]}" --no-store -o fresh > log 2>&1 || { cat log >&2; fail "$1: fresh build"; }
    cmp indexed fresh || fail "$1: the index changed the program"
    [[ $(./indexed) == 17 ]] || fail "$1: output"
    "$compiler" query "${common[@]}" "${kept[@]}" --kind neighborhood --id total > log 2>&1 || { cat log >&2; fail "$1: query"; }
    printf '%s\n' '{"version":1,"operations":[{"op":"rename","id":"total","name":"altogether"}]}' > request
    "$compiler" edit "${common[@]}" --store-key "$fixture/key" --request request > log 2>&1 || { cat log >&2; fail "$1: rename"; }
    [[ $(grep -c 'altogether(' main.vva) == 2 ]] || fail "$1: rename left the source as it was"
}
check shapes & shapes=$!
check regex & regex=$!
wait "$shapes" || { wait "$regex" || true; exit 1; }
wait "$regex"
cd "$fixture/shapes"
for id in first second third fourth; do
    "$compiler" query main.vva --source-dir . --library-dir "$library" --store store --store-key "$fixture/key" --kind meta --id "$id" > log 2>&1 \
        || { cat log >&2; fail "meta $id"; }
    grep -q 'origin=generated' log || { cat log >&2; fail "$id is not marked as generated"; }
done
printf 'ok macro argument places: 2 programs indexed, queried and renamed, 4 generated functions\n'
