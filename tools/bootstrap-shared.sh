#!/usr/bin/env bash
# Hand one job's proven compiler to the other jobs of the same workflow run.
# The bootstrap job records both digests as job outputs. Consumers compare the
# downloaded file with those outputs, never with a digest stored beside it.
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

case "${1:-}:$#" in
    # Build and prove the fixed point, then print the token for the consumers.
    build:1)
        [[ ! -e $compiler && ! -L $compiler ]] || refuse 'a compiler already exists'
        before=$(inputs)
        sh tools/bootstrap.sh >&2
        [[ $(inputs) == "$before" ]] || refuse 'changed inputs during bootstrap'
        regular
        digest=$(sha256sum "$compiler")
        printf '%s:%s\n' "$before" "${digest%% *}"
        ;;
    verify:2)
        [[ $2 =~ ^[0-9a-f]{64}:[0-9a-f]{64}$ ]] || refuse 'missing or malformed bootstrap digests'
        regular
        digest=$(sha256sum "$compiler")
        [[ ${digest%% *} == "${2#*:}" ]] || refuse 'compiler SHA-256 differs from the bootstrap job'
        [[ $(inputs) == "${2%:*}" ]] || refuse 'bootstrap inputs differ from the bootstrap job'
        # Artifacts lose the mode. Nothing executes the file before this point.
        chmod +x "$compiler"
        reuse=()
        if [[ -n ${VALVALIA_STORE_KEY:-} ]]; then reuse=(--store "${VALVALIA_STORE:-target/store}" --store-key "$VALVALIA_STORE_KEY"); fi
        "$compiler" check-library --library-dir library "${reuse[@]}"
        printf 'ok shared bootstrap (compiler sha256=%s)\n' "${2#*:}"
        ;;
    *) echo 'usage: bootstrap-shared.sh build | verify INPUTS:COMPILER' >&2; exit 2 ;;
esac
