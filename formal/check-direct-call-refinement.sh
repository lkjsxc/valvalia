#!/bin/sh
# Check the direct call and typed drop in the same pinned artifact.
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
cd "$here/.."
# Pin the manually decoded specimen. Lean does not parse these bytes.
sha256sum -c <<'PIN'
f2631fcde17b7b6255b55c72ffee9ad4ede306337311f4d5dd59dd946994c838  tests/fixtures/authority_ceiling/direct.vvair
PIN

out=$(mktemp -d /tmp/velvalia-direct.XXXXXXXX)
trap 'rm -rf "$out"' EXIT
trap 'exit 1' HUP INT TERM
cd "$out"
mkdir src deps
cat >manifest <<'MODULES'
src/UnitEffects.lean Init
src/UnitEffectsCheck.lean UnitEffects
src/DirectCallRefinement.lean UnitEffects UnitEffectsCheck
src/TypedDropRefinement.lean UnitEffects UnitEffectsCheck DirectCallRefinement
MODULES
set -- UnitEffects UnitEffectsCheck DirectCallRefinement TypedDropRefinement
for module do cp "$here/$module.lean" src/; done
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
RESULTS
sh "$here/check-axioms.sh" imports names audit
cat audit.log
for module do cmp "src/$module.lean" "$here/$module.lean"; done
