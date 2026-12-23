#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p target
# --handoff runs a local consumer while the private fixed-point record is live.
# --unproved stops at generation two, and --prove later requires target/valvalia
# to reproduce itself. Only tools/bootstrap-shared.sh uses this pair.
handoff=
mode=full
case "${1:-}:$#" in
    :0) ;;
    --unproved:1|--prove:1) mode=${1#--} ;;
    --handoff:1) echo "usage: bootstrap.sh [--handoff command ... | --unproved | --prove]" >&2; exit 1 ;;
    --handoff:*) shift; handoff=1 ;;
    *) echo "usage: bootstrap.sh [--handoff command ... | --unproved | --prove]" >&2; exit 1 ;;
esac
# Measured producer policy; ordinary program builds still default to zero.
bootstrap_inline_limit=64
# The compiler recurses with source nesting, so it asks for more than the default
# 256 MiB stack ceiling. handoff-check.sh and witness/check.sh use the same value.
bootstrap_stack_bytes=4294967296
bootstrap_store="${VALVALIA_STORE:-target/store}"
bootstrap_key="${VALVALIA_STORE_KEY:-$(sh tools/store-key.sh || true)}"
mkdir -p "$bootstrap_store"
bootstrap_directory=$(mktemp -d target/bootstrap.XXXXXX)
trap 'rm -rf "$bootstrap_directory"' EXIT
trap 'exit 1' HUP INT TERM
if [ -n "$handoff" ]; then
    before=$(bash tools/bootstrap-handoff.sh inputs "$bootstrap_key" "$bootstrap_store")
fi
# generation COMPILER OUTPUT [store flags]: one current-emitter build.
generation() {
    generation_compiler=$1 generation_output=$2
    shift 2
    "$generation_compiler" build src/main.vva --library-dir library --runtime-source library/runtime.vva --inline-limit "$bootstrap_inline_limit" --stack-bytes "$bootstrap_stack_bytes" -o "$generation_output" "$@"
}
prove() {
    # No store: every byte of this generation comes from the compiler under proof.
    generation target/valvalia "$bootstrap_directory/confirmed" --no-store
    cmp target/valvalia "$bootstrap_directory/confirmed"
    printf 'ok bootstrap fixed point\n'
}
bootstrap() {
    set --
    if [ -n "$bootstrap_key" ]; then set -- --store "$bootstrap_store" --store-key "$bootstrap_key"; fi
    gzip -dc seed/valvalia.gz > "$bootstrap_directory/valvalia"
    chmod +x "$bootstrap_directory/valvalia"
    # The stored seed checks compiler source with its own pinned source library.
    # The compiler embeds the current library text and checks it from generation two;
    # new ordinary library syntax must not require an ungated seed refresh.
    # A seed older than --stack-bytes has no ceiling. The bridge below then sets it.
    bootstrap_seed_stack=
    case $("$bootstrap_directory/valvalia" 2>&1 || true) in
        *--stack-bytes*) bootstrap_seed_stack="--stack-bytes $bootstrap_stack_bytes" ;;
    esac
    # shellcheck disable=SC2086 # Two words or none.
    "$bootstrap_directory/valvalia" build src/main.vva --runtime-source library/runtime.vva --inline-limit "$bootstrap_inline_limit" $bootstrap_seed_stack -o target/valvalia "$@"
    generation target/valvalia "$bootstrap_directory/reproduced" "$@"
    if [ "$mode" = unproved ]; then
        cp "$bootstrap_directory/reproduced" target/valvalia
        printf 'built generation two; its fixed point is not proved yet\n'
        return
    fi
    # A stored seed may predate a sealed-runtime change while still accepting all
    # compiler source. Require two consecutive current-emitter generations to agree;
    # a bridging generation does not refresh the seed or waive the fixed point.
    if ! cmp -s target/valvalia "$bootstrap_directory/reproduced"; then
        read -r bootstrap_load_before bootstrap_other < /proc/loadavg
        bootstrap_started=$(date +%s%N)
        generation "$bootstrap_directory/reproduced" "$bootstrap_directory/confirmed" "$@"
        cmp "$bootstrap_directory/reproduced" "$bootstrap_directory/confirmed"
        cp "$bootstrap_directory/reproduced" target/valvalia
        read -r bootstrap_load_after bootstrap_other < /proc/loadavg
        printf 'ok bootstrap seed bridge (%s ms, load %s -> %s)\n' "$((($(date +%s%N)-bootstrap_started)/1000000))" "$bootstrap_load_before" "$bootstrap_load_after"
    fi
    target/valvalia check-library --library-dir library "$@"
    printf 'ok bootstrap\n'
}
if [ "$mode" = prove ]; then prove; else bootstrap; fi
if [ -n "$handoff" ]; then
    after=$(bash tools/bootstrap-handoff.sh inputs "$bootstrap_key" "$bootstrap_store")
    [ "$before" = "$after" ] || { echo 'FAIL bootstrap handoff: changed inputs during bootstrap' >&2; exit 1; }
    cmp target/valvalia "$bootstrap_directory/reproduced"
    compiler_digest=$(sha256sum "$bootstrap_directory/reproduced")
    owner=$(bash tools/bootstrap-handoff.sh owner "$$")
    compiler_digest=${compiler_digest%% *}
    receipt="$bootstrap_directory/handoff"
    (umask 077; printf 'valvalia-bootstrap-handoff-v2\n%s\n%s\n%s\n' "$owner" "$after" "$compiler_digest" > "$receipt")
    VALVALIA_BOOTSTRAP_HANDOFF="$receipt" VALVALIA_STORE="$bootstrap_store" VALVALIA_STORE_KEY="$bootstrap_key" "$@"
    [ ! -e "$receipt" ] || { echo 'FAIL bootstrap handoff: receipt was not consumed' >&2; exit 1; }
fi
