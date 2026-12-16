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
modules='ReferentCut ReferentCutGhost ReferentCutSound ReferentCutLinks ReferentCutControls'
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
# A method by its name. Each name used here belongs to one method.
method_text() {
    awk -v name="$2" '
        index($0, "    fn " name "(") == 1 { on = 1 }
        on { print }
        on && /^    }/ { exit }
    ' "$1"
}
kernel=$root/src/check/kernel.vva
{
    for name in is_prefix holds_reference overlaps_bound conflicts conflicts_at \
        crossed_conflicts name_cut check_external_write bound_covers covered_retired \
        prune_covered unexcused inherit_parent retire_parent extend_bounds drop_parent \
        overlaps_sources copies_reference; do
        function_text "$kernel" "$name"
    done
    function_text "$root/src/facts/scalar.vva" path_overlaps
} >modeled.vva
[ "$(grep -c '^}' modeled.vva)" -eq 19 ] || refuse 'a modeled kernel function is missing'
# The four `Parent` methods, and `Loans::push` and `Loans::remove_place`.
for name in live same_loan covers along push remove_place; do
    method_text "$kernel" "$name"
done >methods.vva
[ "$(grep -c '^    }' methods.vva)" -eq 6 ] || refuse 'a modeled method is missing'
[ "$(grep -c '^    fn ' methods.vva)" -eq 6 ] || refuse 'a modeled method is not alone'
for name in live same_loan covers along push remove_place; do
    [ "$(grep -c "^    fn $name(" "$kernel")" -eq 1 ] || refuse "more than one method named $name"
done
# Blocks inside a function, from the first line that contains START to the
# next line that contains END: one step of `walk_origin` through a holder,
# the end of its path, the conflict test of `access` against one loan, the
# loan a parameter holds at entry, and `Op::Borrow` with the loan it records.
block_text() {
    function_text "$kernel" "$1" | awk -v start="$2" -v end="$3" '
        !on && index($0, start) { on = 1 }
        on { print }
        on && index($0, end) { done = 1; exit }
        END { if (!done) print "unterminated block" }
    '
}
{
    block_text walk_origin 'let mut visited = visited;' \
        'pending.push((next, path, effects.clone(), rest));'
    block_text walk_origin 'let mut source = source;' \
        'finish_path(&mut sources, &mut parents, source, path);'
    block_text access 'for holder in candidates {' \
        '|| crossed_conflicts(loan, &parents, &resolved.crossed, write)'
    block_text check_function_body 'root: Root::Parameter(i),' '});'
    block_text check_function_body 'Op::Borrow {' '});'
} >blocks.vva
sha256sum -c >/dev/null <<'PIN' || refuse 'a modeled kernel function changed'
314669649746480fce4144a0efd7361e2b8444d9ea0ae7ee7528aec95cae8caf  modeled.vva
a84391877612ec64af94c2d54d6ba473b29eaed967a9ce8aca0d3be2f1de8203  methods.vva
46dd8190b367d16159d45501615389ec60699a15b9364146b882bcda35ed0e66  blocks.vva
PIN
# The other places the model relies on, each inside its function: the
# sources of `access`, and why a borrow's destination holds no loan. `put`
# refuses a destination that may own a value, and a local ends through
# `forget`, which ends its loans through `remove_place`.
bound() {
    "$1" "$kernel" "$2" | grep -Fq -- "$3" || refuse "$2 no longer has: $3"
}
bound function_text access 'let resolved = resolve_place(state, types, function, place);'
bound function_text put 'if state.maybe_live.at(local) {'
bound function_text forget 'remove_provenance(state, &Place::local(local));'
bound function_text remove_provenance 'state.loans.remove_place(place);'

# Source policy and escape scan.
{
    printf '%s\n' "$out/src/ReferentCut.lean"
    printf '%s %s\n' "$out/src/ReferentCutGhost.lean" ReferentCut
    printf '%s %s\n' "$out/src/ReferentCutSound.lean" ReferentCutGhost
    printf '%s %s\n' "$out/src/ReferentCutLinks.lean" ReferentCutSound
    printf '%s %s\n' "$out/src/ReferentCutControls.lean" ReferentCutLinks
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
Vva.ReferentCut.boundCovers_sound
Vva.ReferentCut.covers_permits
Vva.ReferentCut.covers_permits_storage
Vva.ReferentCut.coveredRetired_inside
Vva.ReferentCut.joined_from
Vva.ReferentCut.stepped_from
Vva.ReferentCut.stepped_link_sound
Vva.ReferentCut.live_excuse_sound
Vva.ReferentCut.retired_excuse_sound
Vva.ReferentCut.touched_name_checked
Vva.ReferentCut.own_refused_or_excused
Vva.ReferentCut.retired_refused_or_excused
Vva.ReferentCut.referent_access_untouched
Vva.ReferentCut.admitted_access_untouched
Vva.ReferentCut.admitted_write_unread
Vva.ReferentCut.retired_access_untouched
Vva.ReferentCut.retired_write_unread
Vva.ReferentCut.covered_access_untouched
Vva.ReferentCut.covered_write_unread
Vva.ReferentCut.pruned_access_untouched
Vva.ReferentCut.pruned_write_unread
Vva.ReferentCut.unlinked_access_untouched
Vva.ReferentCut.unlinked_write_unread
Vva.ReferentCut.external_write_same
Vva.ReferentCut.body_stable
Vva.ReferentCut.names_at_entry
Vva.ReferentCut.body_access_untouched
Vva.ReferentCut.borrowLoan_links
Vva.ReferentCut.borrow_source
Vva.ReferentCut.borrow_names
Vva.ReferentCut.borrow_linkSound
Vva.ReferentCut.borrow_frame
Vva.ReferentCut.endChild_links
Vva.ReferentCut.outlive_linkSound
Vva.ReferentCut.recorded_kept
Vva.ReferentCut.recorded_access_untouched
Vva.ReferentCut.recorded_write_unread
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
Vva.ReferentCut.reborrow_links
Vva.ReferentCut.reborrow_admitted
Vva.ReferentCut.reborrow_descends
Vva.ReferentCut.link_countermodel
Vva.ReferentCut.retired_counterexample
Vva.ReferentCut.sibling_excused
Vva.ReferentCut.sibling_descends
Vva.ReferentCut.borrow_records
Vva.ReferentCut.finish_records
Vva.ReferentCut.reuse_recorded
Vva.ReferentCut.reuse_history
Vva.ReferentCut.stale_link_countermodel
Vva.ReferentCut.loop_rule_prunes
Vva.ReferentCut.old_text_agrees_on_storage
Vva.ReferentCut.old_covers_agrees_on_storage
Vva.ReferentCut.old_text_uncovered
Vva.ReferentCut.old_covers_unpermitted
Vva.ReferentCut.old_text_prunes_referent
Vva.ReferentCut.old_pruned_access_untouched
Vva.ReferentCut.old_pruned_write_unread
Vva.ReferentCut.old_text_untyped_control
NAMES
[ "$(wc -l <audit.names)" -eq 78 ] || refuse 'expected 78 named results'
sh "$here/check-axioms.sh" "$out/audit.imports" "$out/audit.names" "$out/audit"
cat audit.log

# The kernel must refute each weakened reading: that the test without the
# crossed storages, without the link or without the retired footprints
# refuses its counterexample, that the test refuses what a link or the cut
# excuses, that the rule before the cut admitted the copy, that the two
# dropped facts hold in their memories, that the two texts of `bound_covers`
# agree on a referent, that the end of a holder leaves a link to it live,
# that the test tells a live link from a retired one the wrong way, and
# that a shared borrow keeps links past a stored shared reference.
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
copied='[{ retiredK with retired := some { endedK with instruction := none } }]'
wrong WithoutCrossed 'refusesWithoutCrossed (exclusiveR.loan true) (wholeW.place readRA) false = true'
wrong CutRefuses 'refuses (exclusiveAll.loan true) (copyOutside.place [Proj.field 0]) false = true'
wrong OldAdmits 'refuses (exclusiveAll.loan true) ((uncut copyOutside).place [Proj.field 0]) false = false'
wrong ForeignWrite 'checkExternalWrite storageR true [storageX] = true'
wrong SelfOutside 'den world selfMem 0 [Proj.field 0, Proj.deref true] = some outside'
wrong WithoutLink 'refuses (exclusiveAll.loan true) ({ reborrowX with links := [] }.place []) true = false'
wrong LinkRefuses 'refuses (exclusiveAll.loan true) (stray.place []) false = true'
wrong WithoutRetired 'refusesOwnSources (laterX.loan true) (wholeW.place [Proj.field 0]) false = true'
wrong SiblingRefused 'refuses (laterR.loan true) (laterX.place []) true = true'
wrong CopiedExcuses "refuses ({ laterR with links := $copied }.loan true) ({ laterX with links := $copied }.place []) true = false"
wrong OldCovers 'boundCovers storageAll referentName = true'
wrong OldPruneKeeps '(pruneCoveredOld referentCarrier).parents = referentCarrier.parents'
wrong CutPruneDrops '(pruneCovered referentCarrier).parents = []'
wrong UntypedRefused 'refuses (pruneCoveredOld untypedCarrier) (otherCopy.place []) false = true'
wrong EndKeepsLive '(Held.outlive heldE.loan 7 { holder := earlierX, mutable := true }).holder.links = earlierX.links'
wrong StaleRefused 'refuses (exclusiveAll.loan true) (earlierX.place []) true = true'
wrong RetiredAdmitted 'refuses (exclusiveAll.loan true) (laterX.place []) true = false'
wrong SharedKeepsLinks '(heldE.borrow readRA 9 false outside).holder.links = (heldE.borrow readRA 9 true outside).holder.links'
for module in $modules; do cmp "src/$module.lean" "$here/$module.lean"; done
echo 'Referent cut passed: 25 kernel functions and 5 blocks bound, 78 results audited, 18 weakened readings refuted'
