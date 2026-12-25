#!/usr/bin/env bash
# Shared owners: Rc on both engines, forged direct IR against the independent
# checker and the unchecked interpreter, a handle that appears in a foreign
# sealed type under an old receipt, and an optional rustc comparison.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# -ge 1 && $# -le 2 ]] || { printf 'usage: %s COMPILER [RUSTC]\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
rustc=${2:-}
cases=tests/conformance/rc
jobs=${VALVALIA_RC_JOBS:-2}
mkdir -p target
work=$(mktemp -d "$PWD/target/rc-test.XXXXXX")
trap 'rm -rf -- "$work"' EXIT

# The installed binary must carry the same library as an explicit source root.
for engine in native interpreter; do
    [[ $("$compiler" run "$cases/rc_values.vva" --engine "$engine" --no-store) == 42 ]]
done

# Independent configurations run side by side, at most $jobs at once.
running=()
for mode in off on; do
    for limit in 0 64; do
        while (($(jobs -pr | wc -l) >= jobs)); do sleep 0.2; done
        "$compiler" test "$cases" --library-dir library --no-store --jobs 1 \
            --debug-assertions "$mode" --inline-limit "$limit" > "$work/test-$mode-$limit" 2>&1 &
        running+=("$!:test-$mode-$limit")
    done
done
failed=0
for entry in "${running[@]}"; do
    wait "${entry%%:*}" || failed=1
    cat "$work/${entry#*:}"
done
[[ $failed == 0 ]]

# Each line: the forged case, the checker's refusal, and what the interpreter,
# which shares no checker logic, says when it executes that raw IR.
forged=0
while IFS='|' read -r name diagnostic refusal; do
    input="$cases/forged_$name.vvair"
    if "$compiler" check "$input" --no-store > "$work/output" 2> "$work/error"; then
        printf 'FAIL %s: the checker admitted forged IR\n' "$name" >&2
        exit 1
    fi
    if ! grep -Fq -- "$diagnostic" "$work/error"; then
        cat "$work/error" >&2
        printf 'FAIL %s: expected %s\n' "$name" "$diagnostic" >&2
        exit 1
    fi
    status=0
    "$compiler" run "$input" --unchecked-ir --engine interpreter --no-store \
        > "$work/output" 2> "$work/error" || status=$?
    if [[ $refusal == admitted\ * ]]; then
        # Nothing executes the forged part, or its harm needs another engine.
        [[ $status == 0 && $(cat "$work/output") == "${refusal#admitted }" ]] || {
            cat "$work/error" >&2
            printf 'FAIL %s: unchecked interpreter expected %s\n' "$name" "$refusal" >&2
            exit 1
        }
    elif [[ $status != 1 || -s $work/output ]] || ! grep -Fq -- "$refusal" "$work/error"; then
        cat "$work/error" >&2
        printf 'FAIL %s: unchecked interpreter expected %s\n' "$name" "$refusal" >&2
        exit 1
    fi
    forged=$((forged + 1))
done <<'CASES'
broken_bounds|E_CONTRACT sealed invariant requires a live guard on this edge|R0001 integer overflow
broken_clone|E_CONTRACT sealed invariant requires a live guard on this edge|admitted 250
broken_clone_read|E_CONTRACT sealed invariant requires a live guard on this edge|admitted 250
broken_downgrade|E_CONTRACT sealed invariant requires a live guard on this edge|admitted 250
broken_erased|E_CONTRACT sealed invariant requires a live guard on this edge|admitted 100
broken_invariant|E_CONTRACT sealed invariant requires a live guard on this edge|admitted 250
broken_take|E_CONTRACT sealed invariant requires a live guard on this edge|admitted 250
capability|E_TYPE Rc payload cannot contain a capability|admitted 42
cell_get_handle|E_TYPE invalid intrinsic or signature|M_INVALID_IR non-Copy value copied
clone_intrinsic|E_TYPE invalid intrinsic or signature|M_INVALID_IR non-Copy value copied
clone_type|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_clone result type differs
deep_view|E_TYPE Rc payload cannot contain views|admitted 42
drop_through|E_BORROW cannot drop a.* through a borrow or indexed collection|M_CONFLICTING_ACCESS write to the shared payload of an rc block
drop_under_view|E_BORROW a conflicts with shared borrow held by view|M_CONFLICTING_ACCESS access to location
erased_authority|E_TYPE Rc payload cannot contain a capability|admitted 42
erased_back|E_DYN dynamic box binding differs from witness payload or interface|M_INVALID_IR dynamic binding mode or payload differs from its witness
erased_borrowed_witness|E_DYN owning dynamic binding requires an owning witness|M_INVALID_IR dynamic binding mode or payload differs from its witness
erased_drop_through|E_BORROW cannot drop a.* through a borrow or indexed collection|M_INVALID_IR dynamic payload can only be dropped through its owning box
erased_drop_under_view|E_BORROW a conflicts with shared borrow held by view|M_CONFLICTING_ACCESS access to location
erased_exclusive|E_BORROW mutable borrow through an immutable place|M_CONFLICTING_ACCESS mutable borrow through an immutable place
erased_kind|E_DYN dynamic box binding differs from witness payload or interface|M_INVALID_IR dynamic binding mode or payload differs from its witness
erased_new|E_UNSUPPORTED unsized values need a borrowed type|M_USE_AFTER_MOVE location is uninitialized, moved, or dropped
erased_par|E_BORROW an Rc or Weak handle cannot cross par because its count is not atomic|M_INVALID_IR par value is not independently transferable
erased_payload|E_DYN dynamic box binding differs from witness payload or interface|M_INVALID_IR dynamic binding mode or payload differs from its witness
erased_take|E_UNSUPPORTED unsized values need a borrowed type|M_INVALID_IR rc_take requires a sized payload
erased_twice|E_MOVE own is uninitialized or moved on a reachable path|M_USE_AFTER_MOVE location is uninitialized, moved, or dropped
erased_under_view|E_BORROW own conflicts with shared borrow held by view|M_CONFLICTING_ACCESS access to location
erased_weak_kind|E_DYN dynamic box binding differs from witness payload or interface|M_INVALID_IR dynamic binding mode or payload differs from its witness
exclusive_through|E_BORROW mutable borrow through an immutable place|M_CONFLICTING_ACCESS mutable borrow through an immutable place
handle_copy|E_MOVE non-Copy value must move|M_INVALID_IR non-Copy value copied
hidden_view|E_TYPE Rc payload cannot contain views|M_CONFLICTING_ACCESS access to location
linear_owner|E_OBLIGATION must-consume payload cannot contain Rc because its handles share storage|admitted 42
linear_payload|E_OBLIGATION must-consume type cannot be nested or borrowed through this storage|M_SEAL only the defining unit may access a sealed representation through a declared member of Token in probe
live_at_return|E_IR return leaves a value without an explicit drop|M_MISSING_DROP return leaves a live local without explicit cleanup
move_out|E_BORROW cannot move out of a borrow or indexed collection|M_CONFLICTING_ACCESS write to the shared payload of an rc block
move_under_view|E_BORROW a conflicts with shared borrow held by view|M_CONFLICTING_ACCESS access to location
overwrite_live|E_IR replacement of an owned value needs an explicit drop|M_MISSING_DROP owned value requires structural destruction
par|E_BORROW an Rc or Weak handle cannot cross par because its count is not atomic|M_INVALID_IR par value is not independently transferable
take_reference|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_take requires a handle
take_under|E_BORROW a conflicts with shared borrow held by view|M_CONFLICTING_ACCESS access to location
unique_clone_under|E_BORROW a conflicts with exclusive borrow held by m|M_CONFLICTING_ACCESS access to location
unique_drop_under|E_BORROW a conflicts with exclusive borrow held by m|M_CONFLICTING_ACCESS access to location
unique_result|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_unique result type differs
unique_shared|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_unique requires one exclusive reference
unique_twice|E_BORROW a conflicts with exclusive borrow held by m|M_CONFLICTING_ACCESS access to location
unsized_function|E_TYPE Rc payload must be a sized value|admitted 42
unsized_slice|E_TYPE Rc payload must be a sized value|admitted 42
unsized_str|E_TYPE Rc payload must be a sized value|admitted 42
weak_copy|E_MOVE non-Copy value must move|M_INVALID_IR non-Copy value copied
weak_deref|E_TYPE invalid place projection|M_INVALID_IR dereference requires a reference, Box or Rc
weak_downgrade_type|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_downgrade result type differs
weak_downgrade_under|E_BORROW a conflicts with exclusive borrow held by m|M_CONFLICTING_ACCESS access to location
weak_linear_owner|E_OBLIGATION must-consume payload cannot contain Rc because its handles share storage|admitted 42
weak_live_at_return|E_IR return leaves a value without an explicit drop|M_MISSING_DROP return leaves a live local without explicit cleanup
weak_par|E_BORROW an Rc or Weak handle cannot cross par because its count is not atomic|M_INVALID_IR par value is not independently transferable
weak_payload_unsized|E_TYPE Rc payload must be a sized value|admitted 42
weak_payload_view|E_TYPE Rc payload cannot contain views|admitted 42
weak_upgrade_strong|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_upgrade result type differs
weak_upgrade_type|E_TYPE invalid intrinsic or signature|M_INVALID_IR rc_upgrade result type differs
write_through|E_BORROW assignment through an immutable place|M_CONFLICTING_ACCESS assignment through an immutable place
CASES
[[ $forged == $(find "$cases" -name 'forged_*.vvair' | wc -l) ]]
for name in ir_handles ir_unique ir_weak ir_erased ir_erased_weak; do
    [[ $("$compiler" run "$cases/$name.vvair" --unchecked-ir --engine interpreter --no-store) == 42 ]]
done
printf 'ok rc forged IR: %s checker refusals with independent interpreter verdicts\n' "$forged"

# A sealed type gains a hidden handle while its user keeps an old receipt. The
# first version of `pair` already makes, clones and drops handles and erased
# owners, so only whether par may carry the type changes. F is sealed because a
# change to an unsealed type checks its users again whatever the receipt records.
mkdir "$work/src" "$work/store"
head -c 32 /dev/urandom > "$work/key"
cat > "$work/src/units.vva" <<'SOURCE'
const UNITS: &[&str] = &["base=base.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=base"];
const ENTRY: &str = "app::main";
SOURCE
cat > "$work/src/app.vva" <<'SOURCE'
use crate::base::F;
fn eat(f: F) -> u64 { 0 }
pub fn main(mut out: Stdout) -> u64 {
    let (a, b) = F::pair();
    let (x, y) = par { eat(a), eat(b) };
    out.write(b"done\n");
    x + y
}
SOURCE
cat > "$work/common" <<'SOURCE'
use std::rc::Rc;
pub trait Tally { fn tally(&self) -> u64; }
struct P { h: Rc<u64> }
impl Tally for P { fn tally(&self) -> u64 { *self.h } }
impl Drop for P { fn drop(&mut self) { let more = self.h.clone(); drop(more); } }
fn warm() -> u64 {
    let first = Rc::new(1u64);
    let second = first.clone();
    let erased: Box<dyn Tally> = Box::new(P { h: second });
    erased.tally() + *first
}
SOURCE
version() { { cat "$work/common"; cat; } > "$work/src/base.vva"; }
units() {
    "$compiler" build-units units.vva --source-dir "$work/src" --library-dir library \
        --store "$work/store" --store-key "$work/key" --grant out -o "$work/$1" > "$work/$1.stats" 2> "$work/$1.error"
}
admitted() {
    units "$1" || { cat "$work/$1.error" >&2; printf 'FAIL units %s\n' "$1" >&2; exit 1; }
    "$work/$1" > "$work/$1.out"
    [[ $(cat "$work/$1.out") == done ]]
    grep -Fq "$2" "$work/$1.stats" || { cat "$work/$1.stats" >&2; printf 'FAIL units %s: expected %s\n' "$1" "$2" >&2; exit 1; }
}
version <<'SOURCE'
pub sealed struct F { v: Vec<u64> }
impl F { pub fn pair() -> (F, F) {
    let h = Rc::new(warm());
    let more = h.clone();
    let erased: Box<dyn Tally> = Box::new(P { h: h.clone() });
    (F { v: vec![1] }, F { v: Vec::new() })
} }
SOURCE
admitted cold 'checked=2 reused=0'
admitted warm 'checked=0 reused=2'
# The control: another field that par may carry leaves the user's receipt valid.
version <<'SOURCE'
pub sealed struct F { v: Vec<u64>, w: u64 }
impl F { pub fn pair() -> (F, F) {
    let h = Rc::new(warm());
    let more = h.clone();
    let erased: Box<dyn Tally> = Box::new(P { h: h.clone() });
    (F { v: vec![1], w: 1 }, F { v: Vec::new(), w: 2 })
} }
SOURCE
admitted control 'checked=1 reused=1'
version <<'SOURCE'
pub sealed struct F { v: Vec<u64>, h: Rc<u64> }
impl F { pub fn pair() -> (F, F) {
    let h = Rc::new(warm());
    let more = h.clone();
    let erased: Box<dyn Tally> = Box::new(P { h: h.clone() });
    (F { v: vec![1], h: h }, F { v: Vec::new(), h: more })
} }
SOURCE
if units handle; then printf 'FAIL units: an old receipt hid a handle from par\n' >&2; exit 1; fi
grep -Fq 'E_BORROW an Rc or Weak handle cannot cross par' "$work/handle.error" || { cat "$work/handle.error" >&2; exit 1; }
version <<'SOURCE'
use std::rc::Weak;
pub sealed struct F { v: Vec<u64>, w: Weak<u64> }
impl F { pub fn pair() -> (F, F) {
    let h = Rc::new(warm());
    let more = h.clone();
    let erased: Box<dyn Tally> = Box::new(P { h: h.clone() });
    (F { v: vec![1], w: Rc::downgrade(&h) }, F { v: Vec::new(), w: Rc::downgrade(&more) })
} }
SOURCE
if units weak; then printf 'FAIL units: an old receipt hid a weak handle from par\n' >&2; exit 1; fi
grep -Fq 'E_BORROW an Rc or Weak handle cannot cross par' "$work/weak.error" || { cat "$work/weak.error" >&2; exit 1; }
version <<'SOURCE'
pub sealed struct F { v: Vec<u64>, d: Box<dyn Tally> }
impl F { pub fn pair() -> (F, F) {
    let h = Rc::new(warm());
    let more = h.clone();
    let erased: Box<dyn Tally> = Box::new(P { h: h.clone() });
    (F { v: vec![1], d: Box::new(P { h: h }) }, F { v: Vec::new(), d: Box::new(P { h: more }) })
} }
SOURCE
if units erased; then printf 'FAIL units: an old receipt hid an erased handle from par\n' >&2; exit 1; fi
grep -Fq 'E_AUTHORITY par cannot transfer' "$work/erased.error" || { cat "$work/erased.error" >&2; exit 1; }
printf 'ok rc hidden handles invalidate the receipts of par\n'

if [[ -n $rustc ]]; then
    rustc=$(command -v "$rustc")
    rust() {
        local debug=$1 opt=$2 probe="$work/rust-$1-$2" values=0 refusals=0 accepted=0 skipped=0
        for source in "$cases"/*.vva; do
            name=${source##*/}
            # `par` and sealed invariants are not Rust.
            if grep -Eq 'par \{|marker::Invariant' "$source"; then skipped=$((skipped + 1)); continue; fi
            { cat "$source"; printf '\nfn main() { println!("{}", probe()); }\n'; } > "$probe.rs"
            compiled=0
            "$rustc" --crate-name probe --edition=2021 -A warnings --error-format=short \
                -C "opt-level=$opt" -C "debug-assertions=$debug" -C overflow-checks=yes \
                "$probe.rs" -o "$probe" > "$probe.output" 2> "$probe.error" || compiled=$?
            expectation=$(sed -n 's|^// expect: ||p' "$source" | head -n 1)
            case "$expectation" in
                value\ *)
                    [[ $compiled == 0 && "value $("$probe")" == "$expectation" ]] || {
                        cat "$probe.error" >&2; printf 'FAIL Rust %s: expected %s\n' "$name" "$expectation" >&2; exit 1; }
                    values=$((values + 1))
                    ;;
                reject\ *)
                    if grep -Fq '"rustAccept":false' "$source"; then
                        reason=$(sed -n 's/.*"rustCode":"\(E[0-9][0-9]*\)".*/error[\1]/p' "$source")
                        [[ $compiled != 0 && -n $reason ]] && grep -Fq -- "$reason" "$probe.error" || {
                            cat "$probe.error" >&2; printf 'FAIL Rust %s: expected %s\n' "$name" "$reason" >&2; exit 1; }
                        refusals=$((refusals + 1))
                    else
                        # Stricter than Rust by design: a payload holds no view.
                        [[ $compiled == 0 ]] || { cat "$probe.error" >&2; printf 'FAIL Rust %s\n' "$name" >&2; exit 1; }
                        accepted=$((accepted + 1))
                    fi
                    ;;
                *) printf 'FAIL %s has no expectation\n' "$name" >&2; exit 1 ;;
            esac
        done
        printf 'ok rc Rust opt%s debug=%s (%s values, %s shared refusals, %s stricter refusals, %s cases outside Rust skipped)\n' \
            "$opt" "$debug" "$values" "$refusals" "$accepted" "$skipped"
    }
    running=()
    for debug in no yes; do
        for opt in 0 3; do
            while (($(jobs -pr | wc -l) >= jobs)); do sleep 0.2; done
            (rust "$debug" "$opt") & running+=("$!")
        done
    done
    failed=0
    for entry in "${running[@]}"; do wait "$entry" || failed=1; done
    [[ $failed == 0 ]]
fi
