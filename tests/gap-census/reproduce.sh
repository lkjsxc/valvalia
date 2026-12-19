#!/usr/bin/env bash
# Reproduce every recorded table against the selected compiler.
# Default output goes to the ignored target/ tree.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=tests/gap-census
export VALVALIA_GATE_JOBS=${VALVALIA_GATE_JOBS:-4}
export VALVALIA_CENSUS_OUT=${VALVALIA_CENSUS_OUT:-target/gap-census-replay}
mkdir -p "$VALVALIA_CENSUS_OUT"
out=$(realpath "$VALVALIA_CENSUS_OUT")
"$root/run.sh" corpus | tee "$out/corpus.tsv"
"$root/run.sh" minimal | tee "$out/minimal.tsv"
"$root/markers.sh" | tee "$out/markers.tsv"
"$root/units.sh" | tee "$out/units.tsv"
"$root/rust.sh" | tee "$out/rust.tsv"
for table in corpus minimal markers units rust; do
    diff -u "$root/observations/$table.tsv" "$out/$table.tsv"
done
"$root/details.sh" >"$out/minimal-details.txt"
echo 'All five census tables match the pinned observations.'
