#!/bin/sh
# Check the three pinned artifacts, a re-emission and a scalar drop control.
# LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-direct-call-refinement.sh
set -eu
umask 077
unset LEAN_PATH LEAN_SRC_PATH LEAN_SYSROOT
case ${LEAN:-} in
    /*) ;;
    *) echo 'set LEAN to the absolute path of Lean 4.19.0' >&2; exit 1 ;;
esac
[ "$("$LEAN" --short-version)" = 4.19.0 ] || { echo 'expected Lean 4.19.0' >&2; exit 1; }
"$LEAN" --version
here=$(CDPATH= cd "$(dirname "$0")" && pwd -P)
out=$(mktemp -d /tmp/velvalia-direct.XXXXXXXX)
trap 'rm -rf "$out"' EXIT
trap 'exit 1' HUP INT TERM
cd "$out"
mkdir src deps
cp "$here/../tests/fixtures/authority_ceiling/direct.vvair" .
cp "$here/fixtures/field-drop.vvair" "$here/fixtures/optional-ceilings.vvair" .
gzip -dc "$here/../seed/velvalia.gz" >velvalia
chmod 700 velvalia
sha256sum -c <<'PIN'
577394606fc9cbf2766b54e943fb42c6838f6f58654cb77d6c55da4776d57fef  velvalia
f2631fcde17b7b6255b55c72ffee9ad4ede306337311f4d5dd59dd946994c838  direct.vvair
0855b02dee581d36648cfd52d23f0d59e84039f59f98aa4574a206f8dafc3d15  field-drop.vvair
a44c131efde7b4aba2c7e67d67f2a35fd23d05c032e00e7f51428bb2886a9d30  optional-ceilings.vvair
PIN
./velvalia ir direct.vvair --no-store -o reemitted.vvair
./velvalia ir field-drop.vvair --no-store -o field-roundtrip.vvair
cmp field-drop.vvair field-roundtrip.vvair
./velvalia ir optional-ceilings.vvair --no-store -o optional-roundtrip.vvair
sed 's/"file_read" file_close file_read$/"file_close" "file_read"/' optional-ceilings.vvair >sorted
cmp sorted optional-roundtrip.vvair
sed -e 's/ file_close$/ "file_close"/' -e 's/^@\([0-9]*\) /@\1:1 /' direct.vvair >canonical
cmp canonical reemitted.vvair
sha256sum -c <<'PIN'
f23863ce4b650bad3fc5410c90ccd662bcbce64a8f8c9da267eb4714889ea7a9  reemitted.vvair
PIN

# The only changes are the local types of the caller and callee parameters.
# Keep the scalar comparison outside Pinned.checkedText's accepted inputs.
sed 's/^local "owned" 7 let$/local "owned" 6 let/' direct.vvair >scalar-drop.vvair
./velvalia ir scalar-drop.vvair --no-store -o scalar-roundtrip.vvair
sed 's/^local "owned" 7 let$/local "owned" 6 let/' reemitted.vvair >scalar-canonical
cmp scalar-canonical scalar-roundtrip.vvair

# Check each file standalone, without a unit provider or export manifest.
# Check, hash and quote the same private copy. The final LF is significant.
# Keep the direct principal across re-emission. Lean holds the expected pins.
quote_artifact() {
    ./velvalia check "$2" --no-store
    digest=$(sha256sum "$2")
    printf 'def %sScope : UnitKey := ⟨"fixture/%s", "sha256:%s"⟩\n' "$1" "$3" "${digest%% *}"
    printf 'def %sText : String := "' "$1"
    [ "$(tail -c 1 "$2" | wc -l)" -eq 1 ]
    LC_ALL=C awk '
        /[^ -~]|[\\]/ {exit 1}
        { gsub(/"/, "\\\""); printf "%s\\n", $0 }
        END {print "\""}
    ' "$2"
    printf '%s\n' "$digest" | sha256sum --status -c
}
{
    echo 'import UnitEffects'
    echo 'namespace Vva.UnitEffects.Coverage'
    quote_artifact direct direct.vvair direct.vvair
    quote_artifact field field-drop.vvair field-drop.vvair
    quote_artifact optional optional-ceilings.vvair optional-ceilings.vvair
    quote_artifact reemitted reemitted.vvair direct.vvair
    quote_artifact scalarControl scalar-drop.vvair direct.vvair
    echo 'end Vva.UnitEffects.Coverage'
} >src/CoverageInput.lean

cat >manifest <<'MODULES'
src/Scalar.lean Init
src/Native.lean Scalar
src/Input.lean Native
src/Bundle.lean Input
src/UnitEffects.lean Init
src/UnitEffectsCheck.lean UnitEffects
src/DirectCallRefinement.lean UnitEffects UnitEffectsCheck
src/TypedDropRefinement.lean UnitEffects UnitEffectsCheck DirectCallRefinement
src/FieldDropRefinement.lean UnitEffects UnitEffectsCheck TypedDropRefinement
src/CoverageInput.lean UnitEffects
src/InstructionCoverage.lean Bundle UnitEffectsCheck CoverageInput DirectCallRefinement TypedDropRefinement FieldDropRefinement
src/InstructionSites.lean InstructionCoverage
src/CleanupInventory.lean InstructionCoverage
src/PinnedInventory.lean InstructionCoverage
src/ReaderFraming.lean PinnedInventory
src/ScopedDeclarations.lean ReaderFraming InstructionSites CleanupInventory
src/ScopedDrop.lean ScopedDeclarations
src/ScopedDropControls.lean ScopedDrop
src/SiteControls.lean ScopedDeclarations
src/CleanupControls.lean ScopedDeclarations
src/ConstructionControls.lean ScopedDeclarations
src/PublicationControls.lean ScopedDeclarations
src/DeclaredCeilings.lean ScopedDeclarations
MODULES
set -- Scalar Native Input Bundle UnitEffects UnitEffectsCheck DirectCallRefinement \
    TypedDropRefinement FieldDropRefinement CoverageInput InstructionCoverage InstructionSites \
    CleanupInventory PinnedInventory ReaderFraming ScopedDeclarations ScopedDrop \
    ScopedDropControls SiteControls \
    CleanupControls ConstructionControls PublicationControls DeclaredCeilings
for module do
    [ "$module" = CoverageInput ] || cp "$here/$module.lean" src/
done
policy=$here/ProofSourcePolicy.lean
"$LEAN" -j1 -DwarningAsError=true --run "$policy" manifest
export LEAN LEAN_PATH="$out/deps"
for module do
    "$LEAN" -j1 --root=src -DwarningAsError=true -o "deps/$module.olean" "src/$module.lean"
done
"$LEAN" -j1 -DwarningAsError=true --run "$policy" kernel "$@"

printf '%s\n' "$@" >imports
cat >names <<'RESULTS'
Vva.UnitEffects.Direct.CallsAt.edge
Vva.UnitEffects.Direct.Exact.preserves_target
Vva.UnitEffects.Direct.Exact.decoded_edge
Vva.UnitEffects.Direct.Fixture.original
Vva.UnitEffects.Direct.Fixture.same_row_swap
Vva.UnitEffects.Direct.Fixture.inventory_controls
Vva.UnitEffects.Direct.Fixture.alias_target
Vva.UnitEffects.TypedDrop.DropsAt.edge
Vva.UnitEffects.TypedDrop.Exact.typed_cleanup
Vva.UnitEffects.TypedDrop.Exact.file_charge
Vva.UnitEffects.TypedDrop.Fixture.original
Vva.UnitEffects.TypedDrop.Fixture.wrong_key
Vva.UnitEffects.TypedDrop.Fixture.wrong_shape
Vva.UnitEffects.TypedDrop.Fixture.place_controls
Vva.UnitEffects.TypedDrop.Fixture.inventory_controls
Vva.UnitEffects.TypedDrop.Fixture.alias_target
Vva.UnitEffects.FieldDrop.Exact.preserves_place
Vva.UnitEffects.FieldDrop.Aggregate.child
Vva.UnitEffects.FieldDrop.Exact.site
Vva.UnitEffects.FieldDrop.Exact.whole
Vva.UnitEffects.FieldDrop.Exact.projected
Vva.UnitEffects.FieldDrop.Fixture.original
Vva.UnitEffects.FieldDrop.Fixture.swapped_index
Vva.UnitEffects.FieldDrop.Fixture.wrong_resource
Vva.UnitEffects.FieldDrop.Fixture.wrong_target
Vva.UnitEffects.FieldDrop.Fixture.child_order
Vva.UnitEffects.FieldDrop.Fixture.child_alias
Vva.UnitEffects.FieldDrop.Fixture.root_identity
Vva.UnitEffects.Coverage.coverage
Vva.UnitEffects.Coverage.Fixture.original
Vva.UnitEffects.Coverage.Fixture.missing_instruction
Vva.UnitEffects.Coverage.Fixture.common_omission
Vva.UnitEffects.Coverage.Fixture.out_of_body_ordinal
Vva.UnitEffects.Coverage.Fixture.order
Vva.UnitEffects.Coverage.Fixture.wrong_scope
Vva.UnitEffects.Coverage.Fixture.graph_refusal
Vva.UnitEffects.Pinned.changed_bytes
Vva.UnitEffects.Pinned.accepted
Vva.UnitEffects.Pinned.call_edge
Vva.UnitEffects.Pinned.Fixture.pins
Vva.UnitEffects.Pinned.Fixture.extraction
Vva.UnitEffects.Pinned.Fixture.original
Vva.UnitEffects.Pinned.Fixture.reemission
Vva.UnitEffects.Pinned.Fixture.common_substitution
Vva.UnitEffects.Pinned.Fixture.wrong_principal
Vva.UnitEffects.Pinned.Fixture.type_changes
Vva.UnitEffects.Pinned.Fixture.inventory_and_sites
Vva.UnitEffects.Pinned.Fixture.same_graph
Vva.UnitEffects.Framing.originals
Vva.UnitEffects.Framing.optional_measured
Vva.UnitEffects.Framing.code_row
Vva.UnitEffects.Framing.accepted
Vva.UnitEffects.Framing.Controls.sections
Vva.UnitEffects.Framing.Controls.refused
Vva.UnitEffects.Framing.Controls.source_edits
Vva.UnitEffects.Sites.correspondence
Vva.UnitEffects.Cleanup.Exact.typeSlot
Vva.UnitEffects.Cleanup.Exact.node
Vva.UnitEffects.Scoped.accepted
Vva.UnitEffects.Scoped.no_construction_rows
Vva.UnitEffects.Scoped.constructions
Vva.UnitEffects.Scoped.witnesses_iff
Vva.UnitEffects.Scoped.publications
Vva.UnitEffects.Scoped.publications_iff
Vva.UnitEffects.Scoped.Exact.declaration
Vva.UnitEffects.Scoped.Exact.function
Vva.UnitEffects.Scoped.Bound.declared
Vva.UnitEffects.Scoped.Bound.trace
Vva.UnitEffects.Scoped.Bound.slots
Vva.UnitEffects.Scoped.Bound.contract
Vva.UnitEffects.Scoped.measured
Vva.UnitEffects.Scoped.cleanups
Vva.UnitEffects.Scoped.ceiling
Vva.UnitEffects.Scoped.actions
Vva.UnitEffects.Scoped.call
Vva.UnitEffects.Coverage.Covered.bodies_eq
Vva.UnitEffects.Scoped.place_type
Vva.UnitEffects.Scoped.drop
Vva.UnitEffects.Scoped.Fixture.direct_drop
Vva.UnitEffects.Scoped.Fixture.mismatch
Vva.UnitEffects.Scoped.Fixture.direct_path
Vva.UnitEffects.Scoped.Fixture.field_claims
Vva.UnitEffects.Scoped.Fixture.field_drop
Vva.UnitEffects.Scoped.DropControls.target
Vva.UnitEffects.Scoped.DropControls.shape
Vva.UnitEffects.Scoped.DropControls.scalar_pair
Vva.UnitEffects.Scoped.DropControls.sibling
Vva.UnitEffects.Scoped.duplicate
Vva.UnitEffects.Scoped.Fixture.originals
Vva.UnitEffects.Scoped.Fixture.direct_contract
Vva.UnitEffects.Scoped.Fixture.wrong_signature
Vva.UnitEffects.Scoped.Fixture.duplicate_target
Vva.UnitEffects.Scoped.Fixture.identities
Vva.UnitEffects.Scoped.Fixture.call_types
Vva.UnitEffects.Scoped.SiteControls.returns
Vva.UnitEffects.Scoped.SiteControls.missing
Vva.UnitEffects.Scoped.SiteControls.surplus
Vva.UnitEffects.Scoped.SiteControls.targets
Vva.UnitEffects.Scoped.CleanupControls.surplus
Vva.UnitEffects.Scoped.CleanupControls.identity
Vva.UnitEffects.Scoped.CleanupControls.shape
Vva.UnitEffects.Scoped.CleanupControls.fields
Vva.UnitEffects.Scoped.ConstructionControls.surplus
Vva.UnitEffects.Scoped.ConstructionControls.occupied
Vva.UnitEffects.Scoped.ConstructionControls.reemitted
Vva.UnitEffects.Scoped.PublicationControls.surplus
Vva.UnitEffects.Scoped.PublicationControls.definitions
Vva.UnitEffects.Scoped.PublicationControls.reemitted
Vva.UnitEffects.Scoped.Ceilings.no_bindings
Vva.UnitEffects.Scoped.Ceilings.no_publications
Vva.UnitEffects.Scoped.Ceilings.removal
Vva.UnitEffects.Scoped.Ceilings.widening
Vva.UnitEffects.Scoped.Ceilings.substitution
Vva.UnitEffects.Scoped.Ceilings.spelling
Vva.UnitEffects.Scoped.Ceilings.no_cleanups
Vva.UnitEffects.Scoped.Ceilings.presence
Vva.UnitEffects.Scoped.Ceilings.coordinated
RESULTS
sh "$here/check-axioms.sh" imports names audit
cat audit.log
for module do
    [ "$module" = CoverageInput ] || cmp "src/$module.lean" "$here/$module.lean"
done

# Exercise the same layouts and mutations through the actual text reader.
# This I/O driver is outside the proof. Compare the complete serializations
# to the checked files before using its variants.
cat >WriteFrames.lean <<'DRIVER'
import ReaderFraming
open Vva.UnitEffects.Framing
def main : IO Unit := do
  IO.FS.writeFile "optional.original" (render optional.rows)
  for (name, layout) in [("direct", direct), ("field-drop", field)] do
    IO.FS.writeFile (name ++ ".original") (render layout.rows)
    for p in Controls.probes layout do
      IO.FS.writeFile (name ++ "-" ++ p.label ++ ".vvair") (render p.rows)
DRIVER
"$LEAN" -j1 -DwarningAsError=true --run WriteFrames.lean
cmp direct.original direct.vvair
cmp field-drop.original field-drop.vvair
cmp optional.original optional-ceilings.vvair

refusal() {
    file=$1-$2.vvair
    status=0
    ./velvalia check "$file" --no-store >actual 2>&1 || status=$?
    printf '%s:%s:%s: %s\n' "$file" "$3" "${5:-1}" "$4" >expected
    if [ "$status" -ne 1 ] || ! cmp expected actual; then
        echo "unexpected checker result for $file (exit $status)" >&2
        cat actual >&2
        exit 1
    fi
}
for specimen in direct field-drop; do
    case $specimen in
        direct) bound=13; last=25; fn=provider::release ;;
        field-drop) bound=15; last=21; fn=release ;;
    esac
    # Source records and bounds are optional. At top level sources and
    # types can follow functions, and a file can have no functions at all.
    for label in no-source two-sources late-source twice-types late-types no-bound repeat-op no-bodies extra-body; do
        ./velvalia check "$specimen-$label.vvair" --no-store
    done
    for label in empty-bound changed-bound; do
        refusal "$specimen" "$label" 7 \
            "E_AUTHORITY function $fn exceeds declared authority: file_close; call path: $fn -> file_close" 3
    done
    refusal "$specimen" nonhost-bound 7 'E_AUTHORITY unknown authority operation str_len' 3
    refusal "$specimen" no-header 1 'E_IR_TEXT expected velvalia-ir 1 header'
    refusal "$specimen" two-headers 2 'E_IR_TEXT expected type or function'
    refusal "$specimen" lost-quote 2 'E_IR_TEXT unterminated quoted string'
    refusal "$specimen" no-types 1 'E_IR primitive types are missing'
    refusal "$specimen" two-bounds "$bound" 'E_IR_TEXT repeated authority bound'
    refusal "$specimen" repeat-body 1 'E_IR duplicate function name'
    refusal "$specimen" no-end "$((last - 1))" 'E_IR_TEXT missing endfn'
    refusal "$specimen" two-ends "$((last + 1))" 'E_IR_TEXT expected type or function'
    refusal "$specimen" late-op "$((last + 1))" 'E_IR_TEXT expected type or function'
done
refusal direct joined 18 'E_IR_TEXT instruction needs @[file/]source-line[:column]'
./velvalia check field-drop-wide-bound.vvair --no-store
refusal direct wide-bound 17 \
    'E_AUTHORITY function app::close exceeds declared authority: file_read; call path: app::close -> provider::release (declared ceiling) -> file_read' 2
echo 'reader framing: matched three files, 19 checker successes and 26 exact refusals'
