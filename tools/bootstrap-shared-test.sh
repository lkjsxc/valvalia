#!/usr/bin/env bash
# Exercise the hosted compiler handoff with a stub seed, without a real build.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir -p "$scratch"/{src,library,seed,tools}
cp tools/{bootstrap.sh,bootstrap-shared.sh,check.sh,gate-plan.sh,gate-suites.sh,gate-shards.txt,ir-effects.sh,ir-effects.table} "$scratch/tools/"
cd "$scratch"
printf '#!/bin/sh\necho "$PWD/key"\n' > tools/store-key.sh
printf 'fn main() {}\n' > src/main.vva
printf 'runtime\n' > library/runtime.vva
# The stub compiler reproduces itself and leaves a mark whenever it runs.
gzip -c > seed/valvalia.gz <<'SEED'
#!/bin/sh
echo "$1" >> ran
[ "${1:-}" = build ] || exit 0
while [ "$#" -gt 1 ]; do [ "$1" != -o ] || cp "$0" "$2"; shift; done
SEED
token=$(bash tools/bootstrap-shared.sh build 2> build.log)
grep -Fx 'built generation two; its fixed point is not proved yet' build.log > /dev/null
[[ $token =~ ^[0-9a-f]{64}:[0-9a-f]{64}$ ]]
cp target/valvalia good
reset() { rm -rf target ran; mkdir target; cp good target/valvalia; chmod -x target/valvalia; }
refuse() {
    local reason=$1 value=$2 action
    for action in verify prove; do
        if bash tools/bootstrap-shared.sh "$action" "$value" > out 2>&1; then echo "FAIL accepted: $reason" >&2; exit 1; fi
        grep -F "FAIL shared bootstrap: $reason" out
        [[ ! -e ran ]] || { echo 'FAIL ran a refused compiler' >&2; exit 1; }
    done
}
reset
bash tools/bootstrap-shared.sh verify "$token"
[[ $(<ran) == check-library ]]
reset
bash tools/bootstrap-shared.sh prove "$token" > prove.log
grep -Fx "ok shared fixed point (compiler sha256=${token#*:})" prove.log
[[ $(<ran) == build ]]
reset; printf '\n' >> target/valvalia
refuse 'compiler SHA-256 differs from the bootstrap job' "$token"
reset; rm target/valvalia
refuse 'missing or invalid compiler' "$token"
reset; mv target/valvalia real; ln -s ../real target/valvalia
refuse 'missing or invalid compiler' "$token"
reset
for value in '' : "${token#*:}" "$token "; do refuse 'missing or malformed bootstrap digests' "$value"; done
printf '\n' >> src/main.vva
refuse 'bootstrap inputs differ from the bootstrap job' "$token"
printf 'fn main() {}\n' > src/main.vva
printf 'new\n' > library/new.vva
refuse 'bootstrap inputs differ from the bootstrap job' "$token"
rm library/new.vva
# A compiler that does not reproduce itself gets a token but never a proof.
rm -rf target
cp seed/valvalia.gz stable
gzip -c > seed/valvalia.gz <<'SEED'
#!/bin/sh
[ "${1:-}" = build ] || exit 0
input=$0
while [ "$#" -gt 1 ]; do [ "$1" != -o ] || { cat "$input"; echo '# drift'; } > "$2"; [ "$1" != -o ] || chmod +x "$2"; shift; done
SEED
drift=$(bash tools/bootstrap-shared.sh build 2> build.log)
if bash tools/bootstrap-shared.sh prove "$drift" > drift.log 2>&1; then echo 'FAIL proved a drifting compiler' >&2; exit 1; fi
grep -E "(differ|EOF on)" drift.log
if sh tools/bootstrap.sh > drift.log 2>&1; then echo 'FAIL accepted a drifting compiler' >&2; exit 1; fi
grep -E "(differ|EOF on)" drift.log
cp stable seed/valvalia.gz
# The gate itself must stop at a wrong or empty digest and never fall back.
printf '#!/bin/sh\n' > tools/check-roots.sh
cp tools/check-roots.sh tools/harness-closure.sh
cp tools/check-roots.sh tools/ir-effects.sh
for value in '' "${token%:*}:$(printf '0%.0s' {1..64})"; do
    reset
    if VALVALIA_BOOTSTRAP_SHARED=$value VALVALIA_STORE_KEY=key bash tools/check.sh --shard shard-1 > out 2>&1; then
        echo 'FAIL gate accepted a wrong digest' >&2; exit 1
    fi
    grep -F 'FAIL bootstrap (status 1' out
    [[ ! -e ran ]]
done
printf 'ok shared bootstrap handoff and refusals\n'
