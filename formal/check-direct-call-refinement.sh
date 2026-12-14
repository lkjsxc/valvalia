#!/bin/sh
# Check the two pinned artifacts and a separately measured re-emission.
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
cp "$here/fixtures/field-drop.vvair" .
gzip -dc "$here/../seed/velvalia.gz" >velvalia
chmod 700 velvalia
sha256sum -c <<'PIN'
b1f95b5bb52bb06c8ae94c42c80a89c02fb28bfd2be178df4a4611d6b074a227  velvalia
f2631fcde17b7b6255b55c72ffee9ad4ede306337311f4d5dd59dd946994c838  direct.vvair
0855b02dee581d36648cfd52d23f0d59e84039f59f98aa4574a206f8dafc3d15  field-drop.vvair
PIN
./velvalia ir direct.vvair --no-store -o reemitted.vvair
sha256sum -c <<'PIN'
f23863ce4b650bad3fc5410c90ccd662bcbce64a8f8c9da267eb4714889ea7a9  reemitted.vvair
PIN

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
    quote_artifact reemitted reemitted.vvair direct.vvair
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
src/PinnedInventory.lean InstructionCoverage
MODULES
set -- Scalar Native Input Bundle UnitEffects UnitEffectsCheck DirectCallRefinement \
    TypedDropRefinement FieldDropRefinement CoverageInput InstructionCoverage PinnedInventory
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
RESULTS
sh "$here/check-axioms.sh" imports names audit
cat audit.log
for module do
    [ "$module" = CoverageInput ] || cmp "src/$module.lean" "$here/$module.lean"
done
