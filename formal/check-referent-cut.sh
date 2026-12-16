#!/bin/sh
# LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-referent-cut.sh
#
# The cut of a stored shared reference (docs/ir.md, "A `&T` stored behind a
# parameter"): the kernel text the model transcribes, the Lean proofs, their
# source policy and their dependencies. Lean elaboration only; no compiler.
set -eu
umask 077
unset LEAN_PATH LEAN_SRC_PATH LEAN_SYSROOT
export LEAN

refuse() {
    printf 'Referent cut: %s\n' "$1" >&2
    exit 1
}

case ${LEAN:-} in
    /*) ;;
    *) refuse 'set LEAN to the absolute path of Lean 4.19.0' ;;
esac
[ "$("$LEAN" --short-version)" = 4.19.0 ] || refuse 'expected Lean 4.19.0'
here=$(CDPATH= cd "$(dirname "$0")" && pwd -P)
root=$(CDPATH= cd "$here/.." && pwd -P)
mkdir -p "$root/target"
out=$(mktemp -d "$root/target/referent-cut.XXXXXXXX")
trap 'rm -rf "$out"' 0
trap 'exit 1' HUP INT TERM
cd "$out"
mkdir src deps
modules='ReferentCut ReferentCutGhost ReferentCutSound ReferentCutControls'
for module in $modules; do cp "$here/$module.lean" src/; done

# The kernel functions that formal/ReferentCut.lean transcribes, as text. A
# change to one of them fails here: transcribe it again, or retire the proof.
function_text() {
    awk -v name="$2" '
        index($0, "fn " name "(") == 1 || index($0, "pub(crate) fn " name "(") == 1 { on = 1 }
        on { print }
        on && /^}/ { exit }
    ' "$1"
}
kernel=$root/src/check/kernel.vva
{
    for name in is_prefix holds_reference overlaps_bound conflicts conflicts_at \
        crossed_conflicts name_cut check_external_write; do
        function_text "$kernel" "$name"
    done
    function_text "$root/src/facts/scalar.vva" path_overlaps
} >modeled.vva
[ "$(grep -c '^}' modeled.vva)" -eq 9 ] || refuse 'a modeled kernel function is missing'
sha256sum -c >/dev/null <<'PIN' || refuse 'a modeled kernel function changed'
82dcda9210a63a45519868814b53cc9f40fa77307b94deb2b79f8fa5c08b24fd  modeled.vva
PIN
# The two places that use them: the end of a path in `walk_origin` and the
# conflict test of `access`.
bound() {
    grep -Fq -- "$1" "$kernel" || refuse "the kernel no longer has: $1"
}
bound 'let (read, storage) = name_cut(types, function, place, &mut source, copied.written);'
bound 'if read && (stored || borrow.is_some()) {'
bound 'crossed.push((source.clone(), storage));'
bound 'let resolved = resolve_place(state, types, function, place);'
bound '|| crossed_conflicts(loan, &parents, &resolved.crossed, write)'

# Source policy and escape scan.
{
    printf '%s\n' "$out/src/ReferentCut.lean"
    printf '%s %s\n' "$out/src/ReferentCutGhost.lean" ReferentCut
    printf '%s %s\n' "$out/src/ReferentCutSound.lean" ReferentCutGhost
    printf '%s %s\n' "$out/src/ReferentCutControls.lean" ReferentCutSound
} >manifest
"$LEAN" -j1 -DwarningAsError=true --run "$here/ProofSourcePolicy.lean" "$out/manifest"
for module in $modules; do
    awk -f "$here/ancestry-join/scan-escapes.awk" "src/$module.lean" || refuse "escape scan: $module"
done

# Build. A module that prints anything fails.
export LEAN_PATH="$out/deps"
for module in $modules; do
    "$LEAN" -j1 --root=src -DwarningAsError=true -o "deps/$module.olean" "src/$module.lean" \
        >"$module.log" 2>&1 || { cat "$module.log" >&2; refuse "build: $module"; }
    [ ! -s "$module.log" ] || { cat "$module.log" >&2; refuse "$module printed output"; }
done

# Dependencies of every named result: within propext and Quot.sound.
echo ReferentCutControls >audit.imports
cat >audit.names <<'NAMES'
Vva.ReferentCut.holdsReference_storage
Vva.ReferentCut.resolvePlace_wellCut
Vva.ReferentCut.storage_name_unique
Vva.ReferentCut.cut_separation
Vva.ReferentCut.refuses_storage_overlap
Vva.ReferentCut.admitted_access_untouched
Vva.ReferentCut.admitted_write_unread
Vva.ReferentCut.external_write_same
Vva.ReferentCut.body_stable
Vva.ReferentCut.names_at_entry
Vva.ReferentCut.body_access_untouched
Vva.ReferentCut.unique_of_no_exclusive
Vva.ReferentCut.lentMem_lent
Vva.ReferentCut.selfMem_not_lent
Vva.ReferentCut.fact1_countermodel
Vva.ReferentCut.fact1_write_countermodel
Vva.ReferentCut.fact1_old_rule_refuses
Vva.ReferentCut.fact2_countermodel
Vva.ReferentCut.write_back_accepted
Vva.ReferentCut.fact3_counterexample
Vva.ReferentCut.fact3_crossed
Vva.ReferentCut.copy_named
Vva.ReferentCut.copy_reborrow_admitted
Vva.ReferentCut.copy_reborrow_untouched
Vva.ReferentCut.storage_write_admitted
Vva.ReferentCut.storage_write_unread
Vva.ReferentCut.storage_and_referent_apart
NAMES
[ "$(wc -l <audit.names)" -eq 27 ] || refuse 'expected 27 named results'
sh "$here/check-axioms.sh" "$out/audit.imports" "$out/audit.names" "$out/audit"
cat audit.log

# The kernel must refute each weakened reading: that the test without the
# crossed storages refuses the counterexample, that the rule before the cut
# admitted the copy, and that the two dropped facts hold in their memories.
wrong() {
    printf 'import ReferentCutControls\nopen Vva.ReferentCut in\nexample : %s := by decide\n' "$2" >"$1.lean"
    status=0
    "$LEAN" -j1 -DwarningAsError=true "$1.lean" >"$1.log" 2>&1 || status=$?
    if [ "$status" -ne 1 ] ||
        ! grep -Fq "error: tactic 'decide' proved that the proposition" "$1.log" ||
        ! grep -Fxq 'is false' "$1.log"; then
        cat "$1.log" >&2
        refuse "expected the kernel to refute $1"
    fi
}
wrong WithoutCrossed 'refusesWithoutCrossed { sources := [storageR], mutable := true } (resolvePlace storageAll readRA) false = true'
wrong CutRefuses 'refuses { sources := [storageAll], mutable := true } (resolvePlace referentName [Proj.field 0]) false = true'
wrong OldAdmits 'refuses { sources := [storageAll], mutable := true } (resolvePlace (forgetCut referentName) [Proj.field 0]) false = false'
wrong ForeignWrite 'checkExternalWrite storageR true [storageX] = true'
wrong SelfOutside 'den world selfMem 0 [Proj.field 0, Proj.deref true] = some outside'
for module in $modules; do cmp "src/$module.lean" "$here/$module.lean"; done
echo 'Referent cut passed: 9 kernel functions bound, 27 results audited, 5 weakened readings refuted'
