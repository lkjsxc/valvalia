#!/usr/bin/env bash
# A final memo write must not advertise a snapshot it evicted, and an earlier
# command of the same compiler must not make a build that fits refuse.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
fixture=$(mktemp -d target/query-publication.XXXXXX)
finish() {
    local result=$?
    trap - EXIT HUP INT TERM
    if [[ -n "${VALVALIA_QUERY_PUBLICATION_EVIDENCE:-}" ]]; then
        mkdir -p "$VALVALIA_QUERY_PUBLICATION_EVIDENCE"
        for evidence in "$fixture"/*.out "$fixture"/*.err "$fixture"/*.tsv; do
            [[ ! -f "$evidence" ]] || cp "$evidence" "$VALVALIA_QUERY_PUBLICATION_EVIDENCE/"
        done
    fi
    rm -rf "$fixture"
    exit "$result"
}
trap finish EXIT HUP INT TERM
umask 077
mkdir "$fixture/source" "$fixture/roomy" "$fixture/tight" "$fixture/earlier-source" \
    "$fixture/populated-roomy" "$fixture/populated-tight"
head -c 32 /dev/urandom > "$fixture/key"
cat > "$fixture/source/main.vva" <<'SOURCE'
pub fn main() -> u64 { 42u64 }
SOURCE
cat > "$fixture/earlier-source/main.vva" <<'SOURCE'
pub fn earlier(value: u64) -> u64 { value + 7u64 }
pub fn main() -> u64 { earlier(35u64) }
SOURCE
fail() { printf 'query-publication: %s\n' "$*" >&2; exit 1; }
timed() {
    local label=$1
    shift
    local status
    printf '%s\tload-before\t%s\n' "$label" "$(cat /proc/loadavg)" >> "$fixture/timing.tsv"
    # Minimal CI images need no separate time package. The explicit switch
    # exercises exactly the same fallback without changing the host.
    if [[ -x /usr/bin/time && ${VALVALIA_QUERY_PUBLICATION_NO_TIME:-0} != 1 ]]; then
        if /usr/bin/time -f 'wall=%e user=%U sys=%S peak-kib=%M' -o "$fixture/$label.time" \
            "$@" > "$fixture/$label.out" 2> "$fixture/$label.err"; then
            status=0
        else
            status=$?
        fi
    else
        local started elapsed
        started=$(date +%s%N)
        if "$@" > "$fixture/$label.out" 2> "$fixture/$label.err"; then
            status=0
        else
            status=$?
        fi
        elapsed=$(($(date +%s%N) - started))
        printf 'wall=%d.%09d user=NA sys=NA peak-kib=NA\n' \
            "$((elapsed / 1000000000))" "$((elapsed % 1000000000))" > "$fixture/$label.time"
    fi
    printf '%s\tresult\t%s\t%s\n' "$label" "$status" "$(cat "$fixture/$label.time")" >> "$fixture/timing.tsv"
    printf '%s\tload-after\t%s\n' "$label" "$(cat /proc/loadavg)" >> "$fixture/timing.tsv"
    return "$status"
}
inventory() {
    find "$1" -maxdepth 1 -type f ! -name '.budget-lock' -printf '%f\t%s\n' | LC_ALL=C sort
}
common=(main.vva --source-dir "$fixture/source" --no-library --store-key "$fixture/key")
printf 'compiler-sha256\t%s\n' "$(sha256sum "$compiler" | cut -d' ' -f1)" > "$fixture/boundary.tsv"
timed roomy-build "$compiler" build "${common[@]}" --store "$fixture/roomy" \
    --store-bytes 67108864 --index -o "$fixture/program" || fail 'roomy indexed build failed'
snapshot=$(sed -n 's/^VALVALIA_SNAPSHOT \([0-9a-f]*\) .*/\1/p' "$fixture/roomy-build.out")
[[ ${#snapshot} == 64 ]] || fail 'roomy build omitted its snapshot'
timed roomy-query "$compiler" query "${common[@]}" --store "$fixture/roomy" \
    --snapshot "$snapshot" --kind meta --id crate || fail 'roomy snapshot was unusable'
inventory "$fixture/roomy" > "$fixture/roomy-inventory.tsv"

# Budget v2 charges each entry's encoded name, explicit 64-byte owner,
# three length/size words, and its complete envelope. With an empty store,
# checkpoint first writes .budget-index after these two semantic memo puts.
# Removing the final inputs-semantic entry gives the exact preceding boundary;
# this is one derived cap, not a search for a favorable failing capacity.
mapfile -t plans < <(find "$fixture/roomy" -maxdepth 1 -type f -name 'inputs-semantic-*' -printf '%f\n')
[[ ${#plans[@]} == 1 ]] || fail 'expected one final semantic input plan'
plan=${plans[0]}
plan_bytes=$(stat -c '%s' "$fixture/roomy/$plan")
plan_charge=$((plan_bytes + 24 + ${#plan} + 64))
total=$(awk '{ sum += $2 } END { printf "%.0f\n", sum }' "$fixture/roomy-inventory.tsv")
capacity=$((total - plan_charge))
[[ $capacity -gt $plan_charge ]] || fail 'fixture does not isolate the last memo write'
printf 'roomy-bytes\t%s\nlast-plan-bytes\t%s\nlast-plan-charge\t%s\nexact-capacity\t%s\n' \
    "$total" "$plan_bytes" "$plan_charge" "$capacity" >> "$fixture/boundary.tsv"

# Every entry in the tight store is this build's own, so none is an eviction
# victim: the final optional memo write is skipped, everything before it is
# published, and the advertised snapshot answers.
if ! timed tight-build "$compiler" build "${common[@]}" --store "$fixture/tight" \
    --store-bytes "$capacity" --index -o "$fixture/program"; then
    cat "$fixture/tight-build.err" >&2
    fail 'a build whose snapshot fits refused over its optional final memo write'
fi
inventory "$fixture/tight" > "$fixture/tight-inventory.tsv"
[[ ! -e "$fixture/tight/$plan" ]] || fail 'final semantic memo was published past the cap'
# This record proves that publication reached the final memo put: every other
# roomy entry is present, so the skipped write is the last one.
diff <(cut -f1 "$fixture/roomy-inventory.tsv" | grep -vxF "$plan") <(cut -f1 "$fixture/tight-inventory.tsv") \
    || fail 'tight build stopped before the final semantic memo write'
tight_total=$(awk '{ sum += $2 } END { printf "%.0f\n", sum }' "$fixture/tight-inventory.tsv")
[[ $tight_total -le $capacity ]] || fail 'tight store exceeds its cap'
advertised=$(sed -n 's/^VALVALIA_SNAPSHOT \([0-9a-f]*\) .*/\1/p' "$fixture/tight-build.out")
[[ ${#advertised} == 64 ]] || fail 'tight build omitted its snapshot'
timed tight-query "$compiler" query "${common[@]}" --store "$fixture/tight" \
    --snapshot "$advertised" --kind meta --id crate || fail 'tight build advertised an unusable snapshot'

# A true over-budget refusal: one byte below the build's own snapshot
# container, nothing outside its own entries can make room.
container_bytes=$(awk -F'\t' '/^semantic-container-v3-/ { print $2 }' "$fixture/roomy-inventory.tsv")
refusal_capacity=$((container_bytes - 1))
printf 'refusal-capacity\t%s\n' "$refusal_capacity" >> "$fixture/boundary.tsv"
if timed refused-build "$compiler" build "${common[@]}" --store "$fixture/refused" \
    --store-bytes "$refusal_capacity" --index -o "$fixture/refused-program"; then
    fail 'a build whose own snapshot exceeds the cap did not refuse'
fi
[[ ! -s "$fixture/refused-build.out" ]] || fail 'capacity refusal printed a snapshot or partial answer'
grep -q 'E_QUERY_STORE' "$fixture/refused-build.err" || {
    cat "$fixture/refused-build.err" >&2
    fail 'over-budget build did not give the store publication refusal'
}

# Populated store: one compiler, two commands. An earlier indexed build of
# another source leaves its snapshot in the store; the next build alone fits.
# The cap again ends exactly before the later build's final semantic memo
# write. Every entry belongs to the same compiler generation, so the earlier
# command's untouched entries must go first and the later build's own snapshot
# must survive and answer; only a build whose own entries exceed the cap
# (the refusal case above) refuses.
earlier=(main.vva --source-dir "$fixture/earlier-source" --no-library --store-key "$fixture/key")
timed populated-roomy-earlier "$compiler" build "${earlier[@]}" --store "$fixture/populated-roomy" \
    --store-bytes 67108864 --index -o "$fixture/earlier-program" || fail 'roomy earlier build failed'
inventory "$fixture/populated-roomy" > "$fixture/populated-earlier-inventory.tsv"
timed populated-roomy-later "$compiler" build "${common[@]}" --store "$fixture/populated-roomy" \
    --store-bytes 67108864 --index -o "$fixture/program" || fail 'roomy later build failed'
inventory "$fixture/populated-roomy" > "$fixture/populated-inventory.tsv"
mapfile -t later_plans < <(comm -13 <(cut -f1 "$fixture/populated-earlier-inventory.tsv") \
    <(cut -f1 "$fixture/populated-inventory.tsv") | grep '^inputs-semantic-')
[[ ${#later_plans[@]} == 1 ]] || fail 'expected one later semantic input plan'
later_plan=${later_plans[0]}
later_plan_bytes=$(stat -c '%s' "$fixture/populated-roomy/$later_plan")
later_charge=$((later_plan_bytes + 24 + ${#later_plan} + 64))
earlier_total=$(awk '{ sum += $2 } END { printf "%.0f\n", sum }' "$fixture/populated-earlier-inventory.tsv")
populated_total=$(awk '{ sum += $2 } END { printf "%.0f\n", sum }' "$fixture/populated-inventory.tsv")
populated_capacity=$((populated_total - later_charge))
[[ $earlier_total -lt $populated_capacity ]] || fail 'earlier build does not fit under the populated cap'
earlier_containers=$(grep -c '^semantic-container-v3-' "$fixture/populated-earlier-inventory.tsv" || true)
[[ $earlier_containers == 1 ]] || fail 'expected one earlier snapshot container'
printf 'populated-earlier-bytes\t%s\npopulated-bytes\t%s\nlater-plan-charge\t%s\npopulated-capacity\t%s\n' \
    "$earlier_total" "$populated_total" "$later_charge" "$populated_capacity" >> "$fixture/boundary.tsv"
timed populated-earlier "$compiler" build "${earlier[@]}" --store "$fixture/populated-tight" \
    --store-bytes "$populated_capacity" --index -o "$fixture/earlier-program" || fail 'earlier build refused under the populated cap'
earlier_snapshot=$(sed -n 's/^VALVALIA_SNAPSHOT \([0-9a-f]*\) .*/\1/p' "$fixture/populated-earlier.out")
[[ ${#earlier_snapshot} == 64 ]] || fail 'earlier build omitted its snapshot'
if ! timed populated-later "$compiler" build "${common[@]}" --store "$fixture/populated-tight" \
    --store-bytes "$populated_capacity" --index -o "$fixture/program"; then
    cat "$fixture/populated-later.err" >&2
    fail 'an earlier command of the same compiler made a fitting build refuse'
fi
[[ -f "$fixture/populated-tight/$later_plan" ]] || fail 'populated build stopped before its final semantic memo write'
later_snapshot=$(sed -n 's/^VALVALIA_SNAPSHOT \([0-9a-f]*\) .*/\1/p' "$fixture/populated-later.out")
[[ ${#later_snapshot} == 64 ]] || fail 'populated build omitted its snapshot'
timed populated-query "$compiler" query "${common[@]}" --store "$fixture/populated-tight" \
    --snapshot "$later_snapshot" --kind meta --id crate || fail 'populated build advertised an unusable snapshot'
inventory "$fixture/populated-tight" > "$fixture/populated-tight-inventory.tsv"
[[ $(grep -c '^semantic-container-v3-' "$fixture/populated-tight-inventory.tsv" || true) == 1 ]] \
    || fail 'the earlier command'"'"'s snapshot container was not the one evicted'
if timed populated-earlier-query "$compiler" query "${earlier[@]}" --store "$fixture/populated-tight" \
    --snapshot "$earlier_snapshot" --kind meta --id crate; then
    fail 'the earlier snapshot survived although the cap could not hold both'
fi
grep -q 'E_QUERY_SNAPSHOT' "$fixture/populated-earlier-query.err" || fail 'evicted earlier snapshot failed for another reason'
printf 'query-publication: passed at exact %s-byte boundary and %s-byte populated boundary\n' "$capacity" "$populated_capacity"
cat "$fixture/timing.tsv"
