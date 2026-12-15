#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sh tools/check-roots.sh --witness
sh tools/harness-closure.sh
sh tools/harness-closure-test.sh
bash witness/staging-test.sh
if [[ ! -x target/velvalia ]]; then sh tools/bootstrap.sh; fi
export CARGO_TARGET_DIR="$PWD/target/witness"
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-1}"
if [[ ! "$CARGO_BUILD_JOBS" =~ ^[1-4]$ ]]; then
    echo 'CARGO_BUILD_JOBS must be between one and four' >&2
    exit 1
fi
# Worker budget for witness suites that run independent programs side by side
# (tools/f32-witness.sh). The witness job owns its runner, so CI sets the core count.
export VELVALIA_WITNESS_JOBS="${VELVALIA_WITNESS_JOBS:-1}"
if [[ ! "$VELVALIA_WITNESS_JOBS" =~ ^[1-4]$ ]]; then
    echo 'VELVALIA_WITNESS_JOBS must be between one and four' >&2
    exit 1
fi
export CARGO_PROFILE_RELEASE_CODEGEN_UNITS="${CARGO_PROFILE_RELEASE_CODEGEN_UNITS:-1}"
cargo build --manifest-path witness/Cargo.toml --release --quiet
mkdir -p target/witness
# Match the compiler producer policy in tools/bootstrap.sh.
"$CARGO_TARGET_DIR/release/velvalia" build src/main.vva --library-dir library --runtime-source library/runtime.vva --inline-limit 64 -o target/witness/compiler-output
cmp target/velvalia target/witness/compiler-output
rm target/witness/compiler-output
if command -v rustup >/dev/null 2>&1; then
    witness_rustc=$(rustup which rustc)
else
    witness_rustc=$(command -v rustc)
fi
bash witness/packages.sh target/velvalia "$witness_rustc"
target/velvalia test tests/conformance --witness "$witness_rustc"
RUSTC="$witness_rustc" bash tools/core-facade-test.sh target/velvalia --witness
bash tools/directory-rename-new-test.sh target/velvalia --witness "$witness_rustc"
bash tools/directory-identity-test.sh target/velvalia --witness "$witness_rustc"
bash tools/connect-deadline-test.sh target/velvalia --witness "$witness_rustc"
bash tools/tcp-port-test.sh target/velvalia --witness "$witness_rustc"
bash tools/declarative-macro-test.sh target/velvalia --witness "$witness_rustc"
# Full provider and import interpreter replays (including 50 + 23 internal origins)
# and Rust matrices supplement the native-only gate.
bash tools/macro-provider-test.sh target/velvalia "$witness_rustc"
bash tools/macro-provider-dependency-test.sh target/velvalia "$witness_rustc"
# Complete ordinary-provider source/IR interpreter and Rust matrix stays outside the native gate.
bash tools/provider-path-test.sh target/velvalia "$witness_rustc"
bash tools/macro-provider-generated-test.sh target/velvalia "$witness_rustc"
bash tools/macro-provider-generated-origin-test.sh target/velvalia
bash tools/macro-pattern-parity.sh --rust-only "$witness_rustc"
bash tools/qualified-recovery-test.sh target/velvalia "$witness_rustc"
# Passing rustc requires the complete 120-control internal interpreter replay,
# as well as native controls and the opt0/opt3, debug off/on Rust matrix.
bash tools/fragment-integrity-test.sh target/velvalia "$witness_rustc"
bash tools/match-footprint-test.sh target/velvalia "$witness_rustc"
bash tools/literal-statics-test.sh target/velvalia "$witness_rustc"
bash tools/unsafe-footprint-test.sh target/velvalia "$witness_rustc"
bash tools/trait-default-test.sh target/velvalia "$witness_rustc"
bash tools/trait-contract-test.sh target/velvalia "$witness_rustc"
bash tools/trait-regions-test.sh target/velvalia "$witness_rustc"
bash tools/partial-nominal-test.sh target/velvalia "$witness_rustc"
bash tools/nominal-derive-test.sh target/velvalia "$witness_rustc"
bash tools/container-closure-test.sh target/velvalia "$witness_rustc"
# Ordinary Cow/collection Rust opt0/opt3 values and refusals in both configurations.
bash tools/std-cow-test.sh target/velvalia "$witness_rustc"
# HashMap source/IR values and exact refusals, with Rust opt0/opt3 in both modes.
bash tools/std-hashmap-test.sh target/velvalia "$witness_rustc"
# Inert time/address/error values, with independent Rust opt0/opt3 comparisons.
bash tools/std-values-test.sh target/velvalia "$witness_rustc"
bash tools/wide-scalars-test.sh target/velvalia "$witness_rustc"
bash tools/wide-scalars-witness.sh target/velvalia "$witness_rustc"
bash tools/f32-witness.sh target/velvalia "$witness_rustc"
bash tools/derive-hash-test.sh target/velvalia "$witness_rustc"
bash tools/self-item-test.sh target/velvalia "$witness_rustc"
bash tools/derive-hash-origins-test.sh target/velvalia --interpreter
bash tools/module-path-test.sh target/velvalia "$witness_rustc"
bash tools/temporary-files-test.sh target/velvalia --witness "$witness_rustc"
bash tools/type-defaults-origins-test.sh target/velvalia --witness "$witness_rustc"
bash tools/real-programs-rust.sh "$witness_rustc"
bash tools/no-std-test.sh target/velvalia "$witness_rustc"
printf 'ok optional Rust witness and compiler byte identity\n'
