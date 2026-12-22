#!/usr/bin/env bash
# Exercise the compiler policy and replay the same implications on both engines.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C
compiler=$(realpath "$1")
root=tests/fixtures/proof-kernel
umask 077
mkdir -p target
work=$(mktemp -d "$PWD/target/guard-proof.XXXXXX")
expected=20 completed=0 phase=setup
finish() {
    if (($? != 0 || completed != expected)); then
        echo "FAIL guard proofs expected=$expected completed=$completed results=$completed failed during $phase fixture=$work" >&2
        exit 1
    fi
    rm -rf "$work"
    echo "PASS guard proofs expected=$expected completed=$completed results=$completed complete"
}
trap finish EXIT
mkdir "$work/replay"
# Pin both versions of the six contracts over the same real library bodies.
for side in old new; do
    phase=$side
    lib=$work/$side
    cp -R library "$lib"
    net='start <= bytes.len()'
    prefix='!result || prefix.len() <= bytes.len()'
    matches='!result || position <= value.len()'
    split='result.len() <= old(self.len())'
    if [[ $side == new ]]; then
        net='start <= end && end <= bytes.len()'
        prefix="($prefix) && (prefix.len() != 0usize || result)"
        matches='!result || position + needle.len() <= value.len()'
        split='result.len() == old(self.len()) - at'
    fi
    sed -i -E '/^#\[requires\(start <= end && end <= bytes.len\(\)\)\]$/d
        /^fn (decimal|ipv4|ipv6)\(/i #[requires('"$net"')]' "$lib/net.vva"
    sed -i '/^#\[ensures((!result || prefix.len()/d
        /^pub fn starts_with(/i #[ensures('"$prefix"')]' "$lib/bytes.vva"
    sed -i '/^#\[ensures(!result || position + needle.len()/d
        /^fn matches_bytes(/i #[ensures('"$matches"')]' "$lib/str.vva"
    sed -i '/^    #\[ensures(result.len() == old(self.len()) - at)\]$/d
        /^    fn split_off(.*;$/i\    #[ensures('"$split"')]' "$lib/sequence.vva"
    "$compiler" ir library.vva --source-dir "$root" --library-dir "$lib" --no-store -o "$work/$side.vvair"
    # Keep only the six definitions and type table in the replay. Full
    # originals go through CLI admission and policy in each direction below.
    awk '/^fn / {body=1; keep=($2 ~ /^"\$std::(net::(decimal|ipv4|ipv6)"|bytes::starts_with"|str::matches_bytes"|sequence::split_off\$)/)}
         !body || (keep && /^(fn |local |requires |ensures |endfn)/)' "$work/$side.vvair" >"$work/replay/$side.vvair"
    [[ $(grep -c '^fn ' "$work/replay/$side.vvair") == 6 ]]
done
policy() {
    local expect=$1 candidate=$2 parent=$3 code=0
    shift 3
    "$compiler" certificate "$work/$candidate.vvair" --against "$work/$parent.vvair" \
        --policy --no-store --format note-json --limit 1000 "$@" >"$work/$phase.json" 2>"$work/$phase.err" || code=$?
    [[ $code == "$expect" ]]
    if [[ $expect == 0 ]]; then [[ ! -s $work/$phase.err ]]; fi
    completed=$((completed+1))
}
phase=missing
policy 1 new old
jq -e '.counts | .omitted==0 and .by_kind.requires==3 and .by_kind.ensures==3' "$work/missing.json" >/dev/null
[[ $(grep -c '^E_CERTIFICATE_POLICY .* unproved .* proofs=' "$work/missing.err") == 6 ]]
[[ $(sed -n 's/.* proofs=\([^ ]*\) .*/\1/p' "$work/missing.err" | sort -u | wc -l) == 6 ]]
for engine in native interpreter; do
    phase=search-$engine
    "$compiler" run tools/guard-search.vva --no-store --engine "$engine" <"$work/missing.err" >"$work/$engine.proof"
    [[ $(grep -c '^valvalia-proof 1$' "$work/$engine.proof") == 6 ]]
    [[ $(grep -c '^split ' "$work/$engine.proof") == 2 ]]
    policy 0 new old --proof "$work/$engine.proof"
    cmp "$work/missing.json" "$work/$phase.json"
done
proof=$work/native.proof
cmp "$proof" "$work/interpreter.proof"
cp "$proof" "$work/replay/library.proof"
phase=reverse
policy 1 old new --proof "$proof"
[[ $(grep -c '^E_CERTIFICATE_POLICY ' "$work/reverse.err") == 6 ]]
grep -q 'decimal" changed=requires refuted ' "$work/reverse.err"
# Rebinding a tree to the actual reverse goal must still fail arithmetic
# or premise checking, even where no sampled counterexample was printed.
phase=reverse-binding
forward=$(sed -n 's/.*starts_with" .* proofs=\([^ ]*\) .*/\1/p' "$work/missing.err")
reverse=$(sed -n 's/.*starts_with" .* proofs=\([^ ]*\) .*/\1/p' "$work/reverse.err")
[[ -n $forward && -n $reverse && $forward != "$reverse" ]]
sed "s/$forward/$reverse/" "$proof" >"$work/reverse.proof"
policy 1 old new --proof "$work/reverse.proof"
grep -q 'starts_with" changed=ensures unproved E_PROOF unknown premise' "$work/reverse-binding.err"
phase=stale
sed '2s/./0/g' "$proof" >"$work/stale"
policy 1 new old --proof "$work/stale"
[[ $(wc -l <"$work/stale.err") == 1 ]]
grep -q 'decimal" changed=requires unproved ' "$work/stale.err"
phase=rebound
# Keep the exact fresh digest but substitute the proof of a different goal.
sed "3c$(sed -n '6p' "$proof")" "$proof" >"$work/rebound"
policy 1 new old --proof "$work/rebound"
grep -q 'decimal" changed=requires unproved E_PROOF nonzero coefficient' "$work/rebound.err"
# Only a matching signature may try the fallback, even with a proof
# that works for these exact nodes over the original positional slots.
phase=multiple
cat >"$work/a.vva" <<'CASE'
#[requires(x <= z)]
#[requires(y <= z)]
pub fn transitive(x: usize, y: usize, z: usize) -> usize { x }
CASE
sed '1,2c#[requires(x <= y && y <= z)]' "$work/a.vva" >"$work/b.vva"
sed 's/z: usize/z: usize, w: usize/' "$work/b.vva" >"$work/c.vva"
for side in a b c; do
    "$compiler" ir "$work/$side.vva" --no-store -o "$work/$side.vvair"
done
policy 1 b a
"$compiler" run tools/guard-search.vva --no-store <"$work/multiple.err" >"$work/multi.proof"
[[ $(grep -c '^valvalia-proof 1$' "$work/multi.proof") == 2 ]]
phase=both
policy 0 b a --proof "$work/multi.proof"
phase=single
head -n 3 "$work/multi.proof" >"$work/single"
policy 1 b a --proof "$work/single"
grep -q 'transitive" changed=requires unproved ' "$work/single.err"
phase=signature
policy 1 c a --proof "$work/multi.proof"
grep -q 'transitive" changed=requires unproved signature change' "$work/signature.err"
phase=changed
# A sampled counterexample still takes precedence over supplied proofs.
sed 's/y <= z/z <= y/' "$work/b.vva" >"$work/d.vva"
"$compiler" ir "$work/d.vva" --no-store -o "$work/d.vvair"
policy 1 d a --proof "$work/multi.proof"
grep -q 'transitive" changed=requires refuted ' "$work/changed.err"
phase=bad-tree
sed -E '/^(sum|split) /s/ 1$/ 0/' "$proof" >"$work/bad-tree"
policy 1 new old --proof "$work/bad-tree"
[[ $(grep -c 'unproved E_PROOF ' "$work/bad-tree.err") == 6 ]]
phase=duplicate
cat "$proof" "$proof" >"$work/duplicate"
policy 1 new old --proof "$work/duplicate"
grep -q 'E_PROOF duplicate digest' "$work/duplicate.err"
phase=partial
head -n 3 "$proof" >"$work/partial"
policy 1 new old --proof "$work/partial"
[[ $(grep -c '^E_CERTIFICATE_POLICY ' "$work/partial.err") == 5 ]]
phase=usage
for other in "" "--refactor" "--unit-builds --check-imports"; do
    code=0
    "$compiler" certificate "$work/new.vvair" --against "$work/old.vvair" --proof "$proof" $other \
        --no-store >"$work/usage.out" 2>"$work/usage.err" || code=$?
    [[ $code != 0 && ! -s $work/usage.out ]]
    grep -q 'E_USAGE --proof requires certificate --policy' "$work/usage.err"
    completed=$((completed+1))
done
phase=closure
sh tools/harness-closure.sh "$root/policy.vva" "$work/replay" main.vva \
    implication=meaning/implication counterexample=meaning/counterexample guard_proof=meaning/guard_proof
for engine in native interpreter; do
    phase=replay-$engine
    actual=$("$compiler" run main.vva --source-dir "$work/replay" --library-dir "$PWD/library" --engine "$engine" --no-store)
    echo "$phase accepted=$actual expected=6"
    [[ $actual == 6 ]]
    completed=$((completed+1))
done
