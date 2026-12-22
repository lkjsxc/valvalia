#!/usr/bin/env bash
# Compare transformer::load in the worktree and a prior Git revision.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
base=${2:-1fb46bf4}
mkdir -p target
work=$(mktemp -d "$PWD/target/llama-load.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
(cd examples/llama/fixture && sha256sum --quiet --strict -c SHA256SUMS)
sha256sum "$compiler" examples/llama/fixture/tiny.bin
for version in before after; do
    src=$work/$version
    mkdir "$src"
    cp examples/llama/fixture/tiny.bin examples/llama/math.vva "$src/"
    if [[ $version == before ]]; then
        git show "$base:examples/llama/transformer.vva" > "$src/transformer.vva"
        cp bench/llama-load.vva "$src/main.vva"
    else
        cp examples/llama/{transformer,cursor}.vva "$src/"
        { echo 'mod cursor;'; cat bench/llama-load.vva; } > "$src/main.vva"
    fi
    sed -n '/^pub struct Model {/,/^\/\/\/ Rotates/p' "$src/transformer.vva" | sed '1,/^}/d;$d' | wc -lc
    "$compiler" build main.vva --source-dir "$src" --library-dir library --no-store \
        --grant clock --grant out -o "$src/load"
done
wc -lc "$work/after/cursor.vva"
for i in {1..8}; do
    versions=(before after)
    if (( i % 2 == 0 )); then versions=(after before); fi
    for version in "${versions[@]}"; do
        line=$("$work/$version/load")
        echo "$version $line"
        sum=${line##*sum=}
        [[ $sum == "${expected:=$sum}" ]]
    done
done
