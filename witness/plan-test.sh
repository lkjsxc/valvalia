#!/usr/bin/env bash
# Exercise the real CLI and shard boundaries with inert child programs.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir -p "$scratch"/{bin,witness,target}
cp witness/check.sh "$scratch/witness/"
cd "$scratch"
export PATH="$scratch/bin:$PATH"
for program in sh bash rustup python3; do ln -s /bin/true "bin/$program"; done
ln -s /bin/true target/valvalia
# Only cargo-build can supply the producer. Its output must compare byte-for-byte.
cat > bin/cargo <<'BUILD'
#!/bin/bash
set -eu
mkdir -p "$CARGO_TARGET_DIR/release"
echo '#!/bin/bash
cp target/valvalia target/witness/compiler-output' > "$CARGO_TARGET_DIR/release/valvalia"
chmod +x "$CARGO_TARGET_DIR/release/valvalia"
BUILD
chmod +x bin/cargo
run() {
    rm -rf target/witness
    /bin/bash witness/check.sh "$@" 2>log || { cat log >&2; return 1; }
    awk -F '\t' '$1=="witness-time" && $2=="start" && $3=="rustc-resolve" { suites=1; next }
        suites && $1=="witness-time" && $2=="start" {print $3}' log > labels
    test -s labels
}
run
cp labels expected
matrix=$(/bin/bash witness/check.sh --matrix)
mapfile -t shards < <(jq -er '.shard[]' <<< "$matrix")
for shard in "${shards[@]}"; do
    run --shard "$shard"
    cat labels >> selected
done
cmp expected selected
test -z "$(sort selected | uniq -d)"
grep -Fxq producer-compare selected
grep -Fxq conformance selected
grep -Fxq library-impls selected
if /bin/bash witness/check.sh --shard unknown 2>/dev/null; then exit 1; fi
printf 'ok witness partition (%d shards, %d unique steps)\n' "${#shards[@]}" "$(wc -l < selected)"
