#!/usr/bin/env bash
# Hand one job's compiler to the other jobs of the same workflow run.
# The bootstrap job builds generation two and records both digests as job outputs.
# Consumers compare the downloaded file with those outputs, never with a digest
# stored beside it. They may start before the fixed point is proved: the fixed-point
# job proves it for the same digests, and the run's gate fails without that proof.
set -euo pipefail
cd "$(dirname "$0")/.."
refuse() { printf 'FAIL shared bootstrap: %s\n' "$*" >&2; exit 1; }
compiler=target/valvalia

inputs() {
    local unexpected roots=(src library seed tools/bootstrap.sh)
    unexpected=$(find "${roots[@]}" ! -type d ! -type f -print -quit) || refuse 'cannot enumerate bootstrap inputs'
    [[ -z $unexpected ]] || refuse 'non-regular bootstrap input'
    find "${roots[@]}" -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum -z -- | sha256sum | cut -d' ' -f1
}
regular() {
    [[ -f $compiler && ! -L $compiler ]] || refuse 'missing or invalid compiler'
}
# admit INPUTS:COMPILER: make the file executable only if both digests match.
admit() {
    [[ $1 =~ ^[0-9a-f]{64}:[0-9a-f]{64}$ ]] || refuse 'missing or malformed bootstrap digests'
    regular
    digest=$(sha256sum "$compiler")
    [[ ${digest%% *} == "${1#*:}" ]] || refuse 'compiler SHA-256 differs from the bootstrap job'
    [[ $(inputs) == "${1%:*}" ]] || refuse 'bootstrap inputs differ from the bootstrap job'
    # Artifacts lose the mode. Nothing executes the file before this point.
    chmod +x "$compiler"
}

case "${1:-}:$#" in
    # Build generation two, then print the token for the proof and the consumers.
    build:1)
        [[ ! -e $compiler && ! -L $compiler ]] || refuse 'a compiler already exists'
        before=$(inputs)
        sh tools/bootstrap.sh --unproved >&2
        [[ $(inputs) == "$before" ]] || refuse 'changed inputs during bootstrap'
        regular
        digest=$(sha256sum "$compiler")
        printf '%s:%s\n' "$before" "${digest%% *}"
        ;;
    # Prove that exactly the compiler the consumers took reproduces itself.
    prove:2)
        admit "$2"
        sh tools/bootstrap.sh --prove
        admit "$2"
        printf 'ok shared fixed point (compiler sha256=%s)\n' "${2#*:}"
        ;;
    verify:2)
        admit "$2"
        reuse=()
        if [[ -n ${VALVALIA_STORE_KEY:-} ]]; then reuse=(--store "${VALVALIA_STORE:-target/store}" --store-key "$VALVALIA_STORE_KEY"); fi
        "$compiler" check-library --library-dir library "${reuse[@]}"
        printf 'ok shared bootstrap (compiler sha256=%s)\n' "${2#*:}"
        ;;
    *) echo 'usage: bootstrap-shared.sh build | prove INPUTS:COMPILER | verify INPUTS:COMPILER' >&2; exit 2 ;;
esac
