#!/usr/bin/env bash
# Authenticated source units preserve the relation and invalidate changed claims.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 2 ]] || { printf 'usage: %s COMPILER OUTPUT\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
mkdir -p "$2"
work=$(realpath "$2")
mkdir -p "$work/source" "$work/store"
umask 077
head -c 32 /dev/urandom > "$work/key"
fail() { printf 'transport units: %s; logs: %s\n' "$*" "$work" >&2; exit 1; }
cat > "$work/source/units.vva" <<'SOURCE'
const UNITS: &[&str] = &["provider=provider.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=provider"];
const ENTRY: &str = "app::main";
SOURCE
cat > "$work/source/provider.vva" <<'SOURCE'
#[authority()]
pub fn split<'a,'b>(values: &'a mut [i64], spare: &'b mut [i64]) -> (&'a mut i64, &'a mut i64) {
    values.disjoint_mut(0usize, 1)
}
SOURCE
cp "$work/source/provider.vva" "$work/provider.saved"
cat > "$work/source/app.vva" <<'SOURCE'
pub fn main(mut out: Stdout) {
    let mut values = [20i64,22];
    let mut spare = [1i64,2];
    let answer = {
        let (a,b) = crate::provider::split(&mut values, &mut spare);
        *a + *b
    };
    let _ = out.write(format!("{answer}\n").as_bytes());
}
SOURCE
cat > "$work/source/whole.vva" <<'SOURCE'
mod provider; mod app;
pub fn main(out: Stdout) { app::main(out); }
SOURCE
options=(--source-dir "$work/source" --library-dir "$PWD/library" --store "$work/store" --store-key "$work/key" --grant out)
build() {
    "$compiler" build-units units.vva "${options[@]}" -o "$work/image" > "$work/$1.stats" 2> "$work/$1.err" || { cat "$work/$1.err" >&2; fail "$1 build"; }
    "$work/image" > "$work/$1.out" 2> "$work/$1.runerr" || fail "$1 image"
    [[ $(< "$work/$1.out") == 42 && ! -s $work/$1.runerr ]] || fail "$1 output"
}
build cold
build warm
grep -Fq 'checked=2 reused=0' "$work/cold.stats" || fail 'cold admission counts'
grep -Fq 'checked=0 reused=2 emitted=0' "$work/warm.stats" || fail 'warm admission counts'
for engine in native interpreter; do
    "$compiler" run whole.vva --source-dir "$work/source" --library-dir "$PWD/library" --grant out --engine "$engine" --no-store > "$work/whole-$engine.out" 2> "$work/whole-$engine.err" || fail "$engine whole-source run"
    [[ $(< "$work/whole-$engine.out") == 42 && ! -s $work/whole-$engine.err ]] || fail "$engine value"
done
sed -i 's/disjoint_mut(0usize, 1)/disjoint_mut(1usize, 0)/' "$work/source/provider.vva"
build body
grep -Fq 'checked=1 reused=1' "$work/body.stats" || fail 'body edit did not retain the checked caller contract'
cp "$work/image" "$work/prior-image"
# Widening the lifetime-selected origin removes the unique-input relation,
# even though the parameter/result IR types and provider body remain the same.
sed -i "s/spare: &'b mut/spare: \&'a mut/" "$work/source/provider.vva"
status=0
"$compiler" build-units units.vva "${options[@]}" -o "$work/image" > "$work/stale.stats" 2> "$work/stale.err" || status=$?
[[ $status == 1 ]] || fail 'widened origin unexpectedly admitted'
grep -Eq 'E_BORROW|E_UNIT' "$work/stale.err" || { cat "$work/stale.err" >&2; fail 'stale caller refusal code'; }
cmp "$work/image" "$work/prior-image" || fail 'refusal replaced prior linked image'
# An unchanged signature cannot authorize a changed overlapping body.
cp "$work/provider.saved" "$work/source/provider.vva"
sed -i 's/values.disjoint_mut(0usize, 1)/\(\&mut values[0], \&mut values[0]\)/' "$work/source/provider.vva"
status=0
"$compiler" build-units units.vva "${options[@]}" -o "$work/image" > "$work/changed.stats" 2> "$work/changed.err" || status=$?
[[ $status == 1 ]] || fail 'changed overlapping callee unexpectedly admitted'
grep -Eq 'E_BORROW|E_SEPARATION' "$work/changed.err" || { cat "$work/changed.err" >&2; fail 'changed callee refusal code'; }
cmp "$work/image" "$work/prior-image" || fail 'changed callee replaced prior linked image'
cp "$work/provider.saved" "$work/source/provider.vva"
build restored
printf 'ok transport source units: cold/warm/body reuse, both engines, stale caller and changed callee refusals\n'

# Keep the sealed cleanup example identical to the whole-source fixture. Edit
# one numeric path in the body, then publish the change with its own contract.
mkdir -p "$work/owner" "$work/owner-store"
cp "$work/source/units.vva" "$work/owner/"
sed '/^pub fn main/,$d' tests/conformance/transport/owner_take.vva > "$work/owner/provider.vva"
cat > "$work/owner/app.vva" <<'SOURCE'
use crate::provider::Frame;
pub fn main(k: Stdout, d: Stdout, t: Stdout, mut out: Stdout) {
    let item = Frame::make(k, d, t).take();
    out.write(b"|");
    drop(item);
    out.write(b"\n");
}
SOURCE
owner_grants=(--grant k --grant d --grant t)
owner_build() {
    local status=0
    "$compiler" build-units units.vva --source-dir "$work/owner" --library-dir "$PWD/library" \
        --store "$work/owner-store" --store-key "$work/key" "${owner_grants[@]}" --grant out \
        -o "$work/owner-image" > "$work/$1.stats" 2> "$work/$1.err" || status=$?
    if [[ $1 == owner-lie || $1 == supply-lie || $1 == conditional-lie ]]; then
        [[ $status == 1 ]] && grep -Fq E_OWNER_ORIGIN "$work/$1.err" || fail 'owner lie was not refused'
        cmp "$work/owner-image" "$work/owner-before" || fail 'owner lie replaced the prior image'
        return
    fi
    [[ $status == 0 ]] || { cat "$work/$1.err" >&2; fail "$1 build"; }
    grep -Fq "$2" "$work/$1.stats" || { cat "$work/$1.stats" >&2; fail "$1 admission counts"; }
    "$work/owner-image" > "$work/$1.out" 2> "$work/$1.runerr" || fail "$1 image"
    printf '%s\n' "$3" > "$work/$1.expected"
    cmp "$work/$1.expected" "$work/$1.out" || fail "$1 selected the wrong owner"
}
owner_build owner-cold 'checked=2 reused=0' '124|3'
owner_build owner-warm 'checked=0 reused=2 emitted=0' '124|3'
cp "$work/owner-image" "$work/owner-before"
# Two handles write to the same sink. Swapping only the constructor inputs
# keeps the trace but violates the numeric map, even before the client runs.
sed -i 's/data: Slot::Full(Piece { log: d,/data: Slot::Full(Piece { log: t,/; s/tail: Slot::Full(Piece { log: t,/tail: Slot::Full(Piece { log: d,/' "$work/owner/provider.vva"
owner_build supply-lie
sed -i 's/data.Full.0.log, d/data.Full.0.log, t/; s/tail.Full.0.log, t/tail.Full.0.log, d/' "$work/owner/provider.vva"
owner_build supply-rebound 'checked=2 reused=0' '124|3'
cp "$work/owner-image" "$work/owner-before"
sed -i 's/replace(\&mut self.data/replace(\&mut self.tail/' "$work/owner/provider.vva"
owner_build owner-lie
sed -i 's/self.data.Full.0/self.tail.Full.0/' "$work/owner/provider.vva"
owner_build owner-changed 'checked=2 reused=0' '123|4'
printf 'ok owner source units: cold and warm, refused lie, changed map and caller admission\n'

# Only the Err arm changes. An unchanged client must observe the new map.
owner_grants=()
cat > "$work/owner/provider.vva" <<'SOURCE'
pub linear struct Ticket { code: i64 }
impl Ticket {
    #[authority()]
    pub fn mint(code: i64) -> Ticket { Ticket { code } }
    #[authority()]
    pub fn spend(self) -> i64 { let Ticket { code } = self; code }
}
#[authority()]
#[returns_owner(result.Err.0, a)]
pub fn choose(a: Ticket, b: Ticket, empty: bool) -> Result<i64, Ticket> {
    if empty { b.spend(); Err(a) } else { Ok(a.spend() + b.spend()) }
}
SOURCE
cat > "$work/owner/app.vva" <<'SOURCE'
use crate::provider::Ticket;
pub fn main(mut out: Stdout) {
    let value = match crate::provider::choose(Ticket::mint(42), Ticket::mint(99), true) {
        Err(ticket) => ticket.spend(),
        Ok(value) => value,
    };
    out.write(format!("{value}\n").as_bytes());
}
SOURCE
owner_build conditional-cold 'checked=2 reused=0' '42'
owner_build conditional-warm 'checked=0 reused=2 emitted=0' '42'
cp "$work/owner-image" "$work/owner-before"
sed -i 's/b.spend(); Err(a)/a.spend(); Err(b)/' "$work/owner/provider.vva"
owner_build conditional-lie
sed -i 's/result.Err.0, a/result.Err.0, b/' "$work/owner/provider.vva"
owner_build conditional-changed 'checked=2 reused=0' '99'
printf 'ok conditional owner units: refused changed arm, rebound caller sees second ticket\n'
