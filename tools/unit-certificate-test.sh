#!/usr/bin/env bash
# Independent whole-program and unit-local checked-instance comparisons.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C
compiler=$(realpath "${1:-target/valvalia}")
library=$PWD/library
umask 077
mkdir -p target
work=$(mktemp -d "$PWD/target/unit-certificate.XXXXXX")
trap 'status=$?; if ((status)) || [[ ${VALVALIA_UNIT_CERTIFICATE_KEEP:-0} == 1 ]]; then echo "unit certificate fixture: $work" >&2; else rm -rf "$work"; fi' EXIT
mkdir "$work/store"
head -c 32 /dev/urandom > "$work/key"
store=(--store "$work/store" --store-key "$work/key")
for variant in s-parent s-body s-interface s-generic s-guard; do
    mkdir "$work/$variant"
    cp examples/schedule_units/*.vva "$work/$variant/"
done
for variant in d-parent d-widen d-guard; do
    mkdir "$work/$variant"
    cp examples/document_units/*.vva "$work/$variant/"
done
warm() {
    "$compiler" check-units units.vva --source-dir "$work/$1" --library-dir "$library" "${store[@]}"
}
# Warm the parent and candidate before a concrete body edit, at their own roots.
warm s-parent >"$work/s-parent.warm"
warm s-body >"$work/s-body.baseline"
sed -i 's/{} days/{} day(s)/' "$work/s-body/core.vva"
/usr/bin/time -f '%e' -o "$work/s-body.recheck.time" "$compiler" check-units units.vva --source-dir "$work/s-body" --library-dir "$library" "${store[@]}" >"$work/s-body.warm"
grep -F 'checked=1 reused=7' "$work/s-body.warm"
sed -i 's/pub fn days(value: usize)/pub fn days(value: usize, suffix: \&str)/; s/format!("{} days", value)/format!("{} {}", value, suffix)/' "$work/s-interface/core.vva"
sed -i -E 's/days\((project.horizon|summary.wait|entry.delay)\)/days(\1, "days")/g' "$work/s-interface/report.vva"
sed -i 's/items.push(item);/let value = item; items.push(value);/' "$work/s-generic/core.vva"
sed -i '/#\[ensures(result >= left)\]/d' "$work/s-guard/core.vva"
sed -i 's/#\[authority()\]/#[authority(stdout_write)]/' "$work/d-widen/app.vva"
sed -i '/#\[requires(depth <= 8usize)\]/d' "$work/d-guard/components.vva"
for variant in s-interface s-generic s-guard d-parent d-widen d-guard; do
    warm "$variant" >"$work/$variant.warm"
done
unit() {
    local variant=$1 parent=$2
    shift 2
    "$compiler" certificate units.vva --against units.vva --unit-builds --source-dir "$work/$variant" \
        --against-source-dir "$work/$parent" --library-dir "$library" --against-library-dir "$library" \
        "${store[@]}" "$@"
}
whole() {
    local variant=$1 parent=$2
    shift 2
    "$compiler" certificate whole.vva --against whole.vva --source-dir "$work/$variant" \
        --against-source-dir "$work/$parent" --library-dir "$library" --against-library-dir "$library" \
        --no-store "$@"
}
for variant in s-body s-interface s-generic s-guard d-widen d-guard; do
    parent=${variant:0:1}-parent
    start=$(date +%s%N)
    unit "$variant" "$parent" --format json --limit 100000 >"$work/$variant.unit.json"
    stop=$(date +%s%N)
    awk -v a="$start" -v b="$stop" 'BEGIN{printf "%.3f\n",(b-a)/1e9}' >"$work/$variant.unit.time"
    start=$(date +%s%N)
    whole "$variant" "$parent" --format json --limit 100000 >"$work/$variant.whole.json"
    stop=$(date +%s%N)
    awk -v a="$start" -v b="$stop" 'BEGIN{printf "%.3f\n",(b-a)/1e9}' >"$work/$variant.whole.time"
    for mode in unit whole; do
        jq -e '.all_other_instances_identical and .counts.omitted == 0
            and .counts.parent_instances == (.counts.identical + .counts.modified + .counts.removed)
            and .counts.candidate_instances == (.counts.identical + .counts.modified + .counts.added)' "$work/$variant.$mode.json" >/dev/null
        jq -r '.changes[]|select(.kind=="instance")|.identity' "$work/$variant.$mode.json" | sort -u >"$work/$variant.$mode.ids"
    done
    diff -u "$work/$variant.whole.ids" "$work/$variant.unit.ids"
    test -s "$work/$variant.whole.ids"
    printf '%s changed=%s unit_seconds=%s whole_seconds=%s\n' "$variant" "$(wc -l <"$work/$variant.whole.ids")" "$(cat "$work/$variant.unit.time")" "$(cat "$work/$variant.whole.time")"
done
jq -e '.counts.modified==1 and .counts.by_kind["unit-interface"]==0
    and ([.unit_claims[]|select(.unit!="core" and (.claim|startswith("identical-authenticated")))]|length)==7' "$work/s-body.unit.json" >/dev/null
jq -e '[.unit_claims[]|select(.dependency_changed==true)]|length==7' "$work/s-generic.unit.json" >/dev/null
jq -e '[.unit_claims[]|select(.dependency_changed==true)]|length==7' "$work/s-interface.unit.json" >/dev/null
unit s-body s-parent >"$work/s-body.human"
cat "$work/s-body.human"
# A unit manifest is admitted by its relative path and contents, not a source suffix.
for name in UNITS units.manifest; do
    for variant in s-parent s-body; do
        rm -rf "$work/m-$variant"
        cp -R "$work/$variant" "$work/m-$variant"
        mv "$work/m-$variant/units.vva" "$work/m-$variant/$name"
    done
    "$compiler" certificate "$name" --against "$name" --unit-builds --source-dir "$work/m-s-body" \
        --against-source-dir "$work/m-s-parent" --library-dir "$library" --against-library-dir "$library" \
        "${store[@]}" >"$work/manifest-name.human"
    diff -u "$work/s-body.human" "$work/manifest-name.human"
done
# The manifest is opened beneath the granted root on both sides and in the final
# rehash: a directory link or leaf link out of the root, a FIFO, a directory and
# lexical escapes are refused before any manifest byte is read (a FIFO must not
# block), and a source alias spelling cannot pass the duplicate-source check.
hostile=$work/hostile
rm -rf "$hostile" "$work/outside"
cp -R "$work/s-parent" "$hostile"
cp -R "$work/s-parent" "$work/outside"
mv "$work/outside/units.vva" "$work/outside/UNITS"
ln -s ../outside "$hostile/link"
ln -s ../outside/UNITS "$hostile/LEAF"
mkfifo "$hostile/PIPE"
mkdir "$hostile/DIR"
expect_manifest_refusal() {
    local manifest=$1 pattern=$2 order status
    for order in current against; do
        if [[ $order == current ]]; then pair=("$manifest" --against units.vva); else pair=(units.vva --against "$manifest"); fi
        status=0
        timeout 120 "$compiler" certificate "${pair[@]}" --unit-builds --source-dir "$hostile" --against-source-dir "$hostile" \
            --library-dir "$library" --against-library-dir "$library" "${store[@]}" >"$work/hostile.out" 2>"$work/hostile.err" || status=$?
        if [[ $status == 0 || $status == 124 ]]; then echo "manifest $manifest ($order) status $status" >&2; exit 1; fi
        grep -Fq "$pattern" "$work/hostile.err" || { cat "$work/hostile.err" >&2; exit 1; }
    done
    status=0
    timeout 120 "$compiler" check-units "$manifest" --source-dir "$hostile" --library-dir "$library" "${store[@]}" >"$work/hostile.out" 2>"$work/hostile.err" || status=$?
    if [[ $status == 0 || $status == 124 ]]; then echo "check-units $manifest status $status" >&2; exit 1; fi
    grep -Fq "$pattern" "$work/hostile.err" || { cat "$work/hostile.err" >&2; exit 1; }
}
"$compiler" check-units units.vva --source-dir "$hostile" --library-dir "$library" "${store[@]}" >"$work/hostile.control"
expect_manifest_refusal link/UNITS 'open manifest directory beneath source root'
expect_manifest_refusal LEAF 'open regular manifest'
expect_manifest_refusal PIPE 'open regular manifest'
expect_manifest_refusal DIR 'open regular manifest'
# A suffix-shaped SOURCE is scoped like any input (./units.vva names units.vva);
# a manifest name keeps its spelling, so a ., .. or empty component is refused.
for escape in ../outside/UNITS ./UNITS "$work/outside/UNITS" link//UNITS link/../UNITS; do
    expect_manifest_refusal "$escape" 'unit manifest must be a relative path beneath --source-dir'
done
alias=$work/alias
rm -rf "$alias"
cp -R "$work/s-parent" "$alias"
first=$(sed -n 's/.*"\([a-z_]*\)=\([a-z_]*\.vva\)".*/\1=\2/p' "$alias/units.vva" | head -n 1)
source_file=${first#*=}
sed -i "s|\"$first\"|\"$first\", \"alias_unit=./$source_file\"|" "$alias/units.vva"
grep -Fq "alias_unit=./$source_file" "$alias/units.vva"
if "$compiler" check-units units.vva --source-dir "$alias" --library-dir "$library" "${store[@]}" >"$work/alias.out" 2>"$work/alias.err"; then
    echo "alias source spelling accepted" >&2; exit 1
fi
grep -Fq 'sources are relative .vva paths without ., .. or empty components' "$work/alias.err" || { cat "$work/alias.err" >&2; exit 1; }
# Unit sources, their modules and library files are admitted as regular files
# beneath their roots on both certificate sides, including when a warmed receipt
# pins identical bytes: a same-content link or a FIFO (which must not block) is
# refused, while the warmed regular fixture still certifies.
regular_fixture() {
    local name=$1
    rm -rf "$work/$name" "$work/$name-library"
    cp -R "$work/s-parent" "$work/$name"
    cp -R "$library" "$work/$name-library"
    sed -i '1i mod extra;' "$work/$name/core.vva"
    printf '%s\n' 'pub fn probe() -> i64 { 1i64 }' >"$work/$name/extra.vva"
    "$compiler" check-units units.vva --source-dir "$work/$name" --library-dir "$work/$name-library" "${store[@]}" >"$work/$name.warm"
}
certify_pair() {
    local current=$1 against=$2
    timeout 120 "$compiler" certificate units.vva --against units.vva --unit-builds \
        --source-dir "$work/$current" --library-dir "$work/$current-library" \
        --against-source-dir "$work/$against" --against-library-dir "$work/$against-library" "${store[@]}"
}
regular_fixture u-control
certify_pair u-control u-control >"$work/u-control.cert"
grep -Fq 'certificate v1 level=checked-ir' "$work/u-control.cert"
for hostile in source-link source-fifo module-link module-fifo library-link library-fifo; do
    regular_fixture "u-$hostile"
    case $hostile in
        source-*) leaf=$work/u-$hostile/core.vva ;;
        module-*) leaf=$work/u-$hostile/extra.vva ;;
        library-*) leaf=$work/u-$hostile-library/lib.vva ;;
    esac
    mv "$leaf" "$leaf.real"
    case $hostile in
        *-link) ln -s "$(basename "$leaf").real" "$leaf" ;;
        *-fifo) mkfifo "$leaf" ;;
    esac
    for order in current against; do
        if [[ $order == current ]]; then pair=("u-$hostile" u-control); else pair=(u-control "u-$hostile"); fi
        status=0
        certify_pair "${pair[@]}" >"$work/u-hostile.out" 2>"$work/u-hostile.err" || status=$?
        if [[ $status == 0 || $status == 124 ]]; then echo "unit $hostile ($order) status $status" >&2; exit 1; fi
        grep -Fq 'open regular input' "$work/u-hostile.err" || { cat "$work/u-hostile.err" >&2; exit 1; }
    done
done
# Phase control: a watcher waits until the fresh unit load has read core.vva
# (its first close) and only then swaps that leaf for a FIFO, while the unit is
# still being elaborated and checked. The post-check comparison must refuse the
# FIFO through the regular route rather than block on it (status 124), and it
# must be that comparison, not the load or the final check, that refuses. A cold
# store keeps any receipt read from closing core.vva before the load does.
cat >"$work/swap.c" <<'C'
#include <stdio.h>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <unistd.h>
int main(int argc, char **argv) {
    char event[4096];
    int fd = inotify_init1(IN_CLOEXEC);
    if (argc != 3 || fd < 0 || inotify_add_watch(fd, argv[1], IN_CLOSE_NOWRITE) < 0) return 2;
    FILE *ready = fopen(argv[2], "w");
    if (!ready || fclose(ready) != 0) return 2;
    if (read(fd, event, sizeof event) <= 0) return 2;
    if (unlink(argv[1]) != 0 || mkfifo(argv[1], 0600) != 0) return 2;
    return 0;
}
C
gcc -O1 -o "$work/swap" "$work/swap.c"
for order in current against; do
    phase=u-phase-$order
    regular_fixture "$phase"
    rm -rf "$work/phase-store"; mkdir "$work/phase-store"
    rm -f "$work/swap.ready"
    "$work/swap" "$work/$phase/core.vva" "$work/swap.ready" & swapper=$!
    for _ in $(seq 100); do [[ -e $work/swap.ready ]] && break; sleep 0.05; done
    [[ -e $work/swap.ready ]] || { echo 'phase watcher did not start' >&2; exit 1; }
    if [[ $order == current ]]; then pair=("$phase" u-control); else pair=(u-control "$phase"); fi
    status=0
    timeout 120 "$compiler" certificate units.vva --against units.vva --unit-builds \
        --source-dir "$work/${pair[0]}" --library-dir "$work/${pair[0]}-library" \
        --against-source-dir "$work/${pair[1]}" --against-library-dir "$work/${pair[1]}-library" \
        --store "$work/phase-store" --store-key "$work/key" >"$work/phase.out" 2>"$work/phase.err" || status=$?
    if kill -0 "$swapper" 2>/dev/null; then kill "$swapper"; wait "$swapper" || true; echo "phase watcher saw no close ($order)" >&2; exit 1; fi
    wait "$swapper" || { echo "phase watcher failed ($order)" >&2; exit 1; }
    [[ -p $work/$phase/core.vva ]] || { echo "phase swap did not happen ($order)" >&2; exit 1; }
    if [[ $status == 0 || $status == 124 ]]; then echo "phase $order status $status" >&2; cat "$work/phase.err" >&2; exit 1; fi
    grep -Fq 'unit sources changed during checking' "$work/phase.err" || { cat "$work/phase.err" >&2; exit 1; }
done
for variant in s-guard d-guard; do
    parent=${variant:0:1}-parent
    if unit "$variant" "$parent" --policy --limit 0 --format json >"$work/$variant.policy.json" 2>"$work/$variant.policy.err"; then
        echo "policy unexpectedly accepted $variant" >&2; exit 1
    fi
    grep -q 'E_CERTIFICATE_POLICY' "$work/$variant.policy.err"
    jq -e '.counts.omitted>0 and (.changes|length)==0' "$work/$variant.policy.json" >/dev/null
done
# Requiring candidate => baseline must still catch removed guarantees and
# removed preconditions. Dyn slots have only the positional preservation rule.
grep -Fq 'changed=ensures refuted p0:left=1 p1:right=0 result=0' "$work/s-guard.policy.err"
grep -q 'changed=requires refuted p2:depth=9$' "$work/d-guard.policy.err"
grep -Fq 'changed=requires unproved dyn slot' "$work/d-guard.policy.err"
if unit s-body s-parent --refactor --limit 0 >"$work/refactor.out" 2>"$work/refactor.err"; then
    echo 'refactor unexpectedly accepted body edit' >&2; exit 1
fi
grep -q 'E_CERTIFICATE_POLICY' "$work/refactor.err"
# A wider declared ceiling without a gained reachable effect is permitted.
unit d-widen d-parent --policy --limit 0 >/dev/null
# Actual host-effect gains must refuse; added/removed instances appear once in
# human output, although all category counts and JSON rows remain present.
for variant in p-parent p-effect; do
    mkdir "$work/$variant"
    cat >"$work/$variant/units.vva" <<'MANIFEST'
const UNITS: &[&str] = &["app=app.vva"];
const DEPENDS: &[&str] = &[];
const ENTRY: &str = "app::main";
MANIFEST
done
cat >"$work/p-parent/app.vva" <<'SOURCE'
fn old_only() -> i64 { 1 }
pub fn main(mut world: World) {
    assert_eq!(old_only(), 1);
    world.stdout().write(b"ok");
}
SOURCE
cat >"$work/p-effect/app.vva" <<'SOURCE'
fn new_only() -> i64 { 2 }
pub fn main(mut world: World) {
    assert_eq!(new_only(), 2);
    world.stdout().write(b"ok");
    world.stderr().write(b"new");
}
SOURCE
unit p-effect p-parent --limit 100000 >"$work/p-effect.human"
test "$(grep -c '^added .*new_only' "$work/p-effect.human")" = 1
test "$(grep -c '^removed .*old_only' "$work/p-effect.human")" = 1
test "$(grep -c 'old_only\|new_only' "$work/p-effect.human")" = 2
grep -q '^1 changed functions; 1 added functions; 1 removed functions;' "$work/p-effect.human"
if unit p-effect p-parent --policy --limit 0 --format json >"$work/p-effect.policy.json" 2>"$work/p-effect.policy.err"; then
    echo 'policy unexpectedly accepted host effect gain' >&2; exit 1
fi
grep -q 'new reachable host effects=' "$work/p-effect.policy.err"
jq -e '.counts.omitted>0 and (.changes|length)==0' "$work/p-effect.policy.json" >/dev/null
# A checked package note follows calls through reused units, even with no
# interface delta. Compare actual linked output with the whole interpreter.
for variant in s-clean s-later s-offset s-clock; do
    mkdir "$work/$variant"
    cp examples/schedule_units/*.vva "$work/$variant/"
done
sed -i 's/if left > right { left } else { right }/if left < right { right } else { left }/' "$work/s-later/core.vva"
sed -i 's/format!("{} days", value)/let count = value; format!("{} days", count)/' "$work/s-clean/core.vva"
sed -i 's/format!("{} days", value)/let count = value + 1usize; format!("{} days", count)/' "$work/s-offset/core.vva"
cat >> "$work/s-clock/core.vva" <<'VVA'
pub fn sample(mut clock: Clock) { let _now = clock.nanoseconds(); }
VVA
cat >> "$work/s-clock/report.vva" <<'VVA'
pub fn observe(clock: Clock) { crate::core::sample(clock); }
VVA
sed -i 's/authority(stdout_write)/authority(stdout_write, clock_read)/; s/main(mut output: Stdout) {/main(mut output: Stdout, clock: Clock) {\n    crate::report::observe(clock);/' "$work/s-clock/app.vva"
sed -i 's/authority(stdout_write)/authority(stdout_write, clock_read)/; s/main(output: Stdout)/main(output: Stdout, clock: Clock)/; s/app::main(output)/app::main(output, clock)/' "$work/s-clock/whole.vva"
"$compiler" ir tests/change-rules/schedule.vva --no-store -o "$work/schedule-rule.vvair"
observe_schedule() {
    local v=$1 grants=(--grant output)
    if [[ $v == s-clock ]]; then grants+=(--grant clock); fi
    "$compiler" build-units units.vva --source-dir "$work/$v" --library-dir "$library" "${store[@]}" \
        "${grants[@]}" -o "$work/$v.elf" >"$work/$v.build"
    "$work/$v.elf" >"$work/$v.native"
    "$compiler" run whole.vva --source-dir "$work/$v" --library-dir "$library" --no-store \
        --engine interpreter "${grants[@]}" >"$work/$v.interpreter"
    cmp "$work/$v.native" "$work/$v.interpreter"
}
observe_schedule s-parent
cmp examples/schedule_units/expected.txt "$work/s-parent.native"
completed=0
for variant in s-clean s-body s-offset s-later s-guard s-clock; do
    observe_schedule "$variant"
    note=$work/$variant.note.json
    unit "$variant" s-parent --format note-json --limit 10000 --stats >"$note" 2>"$work/$variant.note.stats"
    test "$(grep -c '^VALVALIA_UNIT_DETAIL .* disposition=reused checked_bodies=0 ' "$work/$variant.note.stats")" = 16
    jq -e '.counts as $n | [.impact.affected,.impact.unaffected,.impact.unknown] as $classes |
        $n.omitted==0 and ($n.by_kind|[.[]]|add)==(.changes|length) and
        all($classes[]; .omitted==0 and .count==(.instances|length)) and
        ([$classes[].instances[]]|length)==$n.candidate_instances and
        ([$classes[].instances[]]|unique|length)==$n.candidate_instances and
        (.impact.affected.instances|index("app::ir:app::main")!=null) and
        (.impact.unaffected.instances|index("core::ir:core::identifier")!=null)' "$note" >/dev/null
    case $variant in
        s-clean|s-offset|s-body)
            jq -e '.counts.modified==1 and .counts.by_kind["unit-interface"]==0 and
                ([.unit_claims[]|select(.unit!="core" and (.claim|startswith("identical-authenticated")))]|length)==7 and
                .impact.affected.instances==["app::ir:app::analyze","app::ir:app::main","core::ir:core::days",
                    "report::ir:report::deadline_table","report::ir:report::overview","report::ir:report::render"]' "$note" >/dev/null
            expected="refuse output"
            if [[ $variant == s-clean ]]; then expected=accept; fi ;;
        s-later)
            jq -e '.counts.modified==1 and .counts.by_kind.ensures==0 and
                (.impact.affected.instances|contains(["core::ir:core::later","planner::ir:planner::schedule","metrics::ir:metrics::summarize"]))' "$note" >/dev/null
            expected=accept ;;
        s-guard)
            jq -e 'any(.changes[]; .identity=="ir:core::later" and .kind=="ensures" and
                (.before|startswith("clauses=2 ")) and (.after|startswith("clauses=1 "))) and
                (.impact.affected.instances|contains(["planner::ir:planner::schedule","metrics::ir:metrics::summarize"]))' "$note" >/dev/null
            expected="refuse contract" ;;
        s-clock)
            jq -e '([.changes[] | select(.kind=="authority" and (.after|contains("clock_read")))|.identity] |
                contains(["ir:core::sample","ir:report::observe","ir:app::main"])) and
                any(.changes[]; .identity=="ir:app::main" and .kind=="authority" and
                    .before=="stdout_write;grants=0:Stdout," and .after=="clock_read,stdout_write;grants=0:Stdout,1:Clock,") and
                any(.operation_sites[]; .identity=="report::ir:report::observe" and (.added|length)==1)' "$note" >/dev/null
            expected="refuse authority" ;;
    esac
    if [[ $expected != "refuse output" ]]; then cmp "$work/s-parent.native" "$work/$variant.native"; fi
    for engine in native interpreter; do
        jq -c --rawfile parent "$work/s-parent.$engine" --rawfile candidate "$work/$variant.$engine" \
            '{parent:$parent,candidate:$candidate,note:{counts:.counts,changes:.changes}}' "$note" |
            "$compiler" run "$work/schedule-rule.vvair" --engine "$engine" --no-store --grant input --grant output >"$work/result"
        printf '%s\n' "$expected" | cmp - "$work/result"
        echo "$engine $variant $expected"
        completed=$((completed+1))
    done
done
for variant in s-body s-guard; do
    jq -es '(.[0]|del(.operation_sites,.impact))==.[1]' "$work/$variant.note.json" "$work/$variant.unit.json" >/dev/null
done
unit s-body s-parent --format note >"$work/s-body.note"
grep -Fx 'affected "app::ir:app::main"' "$work/s-body.note"
tail -n "$(wc -l <"$work/s-body.human")" "$work/s-body.note" | cmp - "$work/s-body.human"
unit s-body s-parent --format note-json --limit 0 |
    jq -e '.counts.omitted==1 and .changes==[] and .impact.affected.omitted>1 and .impact.unaffected.omitted>0' >/dev/null
for variant in s-guard s-clock; do
    if unit "$variant" s-parent --format note-json --limit 0 --policy >"$work/truncated" 2>"$work/refusal"; then
        echo "unit note policy accepted $variant" >&2; exit 1
    fi
    grep -q E_CERTIFICATE_POLICY "$work/refusal"
    jq -e '.counts.omitted>0 and .changes==[]' "$work/truncated" >/dev/null
done
# The local Square witness cannot resolve the drop of an app-owned Loud.
# Compare the same destructor edit with and without all witnesses in scope.
mkdir "$work/dyn-parent"
cat >"$work/dyn-parent/units.vva" <<'VVA'
const UNITS: &[&str] = &["core=core.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=core"];
const ENTRY: &str = "app::main";
VVA
cat >"$work/dyn-parent/core.vva" <<'VVA'
pub trait Shape {
    #[authority()]
    fn area(&self) -> u64;
}
pub struct Square { pub side: u64 }
impl Shape for Square {
    fn area(&self) -> u64 { self.side * self.side }
}
pub fn unit_square() -> Box<dyn Shape> { Box::new(Square { side: 1u64 }) }
pub fn discard(shape: Box<dyn Shape>) -> u64 { 7u64 }
VVA
cat >"$work/dyn-parent/app.vva" <<'VVA'
use crate::core::{Shape, discard, unit_square};
struct Loud { size: u64 }
impl Drop for Loud {
    fn drop(&mut self) { let _seen = self.size + 1u64; }
}
impl Shape for Loud {
    fn area(&self) -> u64 { self.size }
}
pub fn main() -> u64 {
    let first = unit_square();
    let shape: Box<dyn Shape> = Box::new(Loud { size: 3u64 });
    discard(first) + discard(shape)
}
VVA
cat >"$work/dyn-parent/whole.vva" <<'VVA'
mod core;
mod app;
pub fn main() -> u64 { app::main() }
VVA
cp -r "$work/dyn-parent" "$work/dyn-edit"
sed -i 's/self.size + 1u64/self.size + 2u64/' "$work/dyn-edit/app.vva"
whole dyn-edit dyn-parent --format note-json --limit 10000 | jq -e '
    .counts.modified==1 and (.changes[0].identity|startswith("ir:<app::Loud as Drop>::drop")) and
    (.impact.affected.instances|index("ir:core::discard")!=null)' >/dev/null
unit dyn-edit dyn-parent --format note-json --limit 10000 | jq -e '
    .counts.modified==1 and (.changes[0].identity|startswith("ir:<app::Loud as Drop>::drop")) and
    (.impact.unknown.instances + .impact.affected.instances|index("core::ir:core::discard")!=null) and
    (.impact.unaffected.instances|index("core::ir:core::discard")==null)' >/dev/null

# Both providers stay in the package. Only the defining target behind the
# facade changes, so no local body change can account for the caller's impact.
mkdir "$work/export-one"
cat >"$work/export-one/units.vva" <<'VVA'
const UNITS: &[&str] = &["one=one.vva", "two=two.vva", "facade=facade.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["facade=one", "app=facade"];
const ENTRY: &str = "app::main";
VVA
echo 'pub fn value() -> u64 { 1u64 }' >"$work/export-one/one.vva"
echo 'pub fn value() -> u64 { 2u64 }' >"$work/export-one/two.vva"
echo 'pub use crate::one::value;' >"$work/export-one/facade.vva"
echo 'pub fn main() -> u64 { crate::facade::value() }' >"$work/export-one/app.vva"
cp -r "$work/export-one" "$work/export-two"
sed -i 's/one::value/two::value/' "$work/export-two/facade.vva"
sed -i 's/facade=one/facade=two/' "$work/export-two/units.vva"
# Keep the three-instance reexport graph independent of concrete library methods.
"$compiler" certificate units.vva --against units.vva --unit-builds --no-library \
    --source-dir "$work/export-two" --against-source-dir "$work/export-one" \
    "${store[@]}" --format note-json --limit 10000 | jq -e '
    .changes==[] and .counts.identical==3 and .impact.affected.instances==["app::ir:app::main"] and
    .impact.unaffected.instances==["one::ir:one::value","two::ir:two::value"]' >/dev/null

# An unchanged descriptor consumer and its caller in another unit remain
# unknown. A local Bind cannot resolve an arbitrary Invoke in the consumer.
mkdir "$work/callback"
cat >"$work/callback/units.vva" <<'VVA'
const UNITS: &[&str] = &["provider=provider.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=provider"];
const ENTRY: &str = "app::main";
VVA
cat >"$work/callback/provider.vva" <<'VVA'
pub fn consume(callback: &fn(i64) -> i64) -> i64 { callback(41i64) }
VVA
cat >"$work/callback/app.vva" <<'VVA'
pub fn main() -> i64 {
    let action = |value| value + 1i64;
    crate::provider::consume(&action)
}
VVA
unit callback callback --format note-json --limit 10000 | jq -e '.changes==[] and
    (.impact.unknown.instances|contains(["provider::ir:provider::consume","app::ir:app::main"]))' >/dev/null
unit callback callback --format note >"$work/callback.note"
grep -Fx 'unknown "app::ir:app::main"' "$work/callback.note"
# A contract over a recursive type names M or N by its number in one program.
# `moved` adds types in front, which changes no contract. In `swapped` the
# function `front` exchanges the numbers, so `view` returns the other view under
# the number that the old contract had. Both forms of certificate must see it.
for variant in parent moved swapped; do
    mkdir "$work/r-$variant"
    printf '%s\n' 'const UNITS: &[&str] = &["tree=tree.vva", "app=app.vva"];' 'const DEPENDS: &[&str] = &["app=tree"];' \
        'const ENTRY: &str = "app::main";' >"$work/r-$variant/units.vva"
    printf '%s\n' 'mod tree;' 'mod app;' 'pub fn main() -> i64 { crate::app::main() }' >"$work/r-$variant/whole.vva"
    front="pub fn front<'x, 'y>(n: N<'x, 'y>) -> i64 { *n.view }"
    view="pub fn view<'a, 'x, 'y>(m: &'a M<'x, 'y>) -> &'y i64 { m.kids[0usize].view }"
    other="pub fn view<'a, 'x, 'y>(m: &'a M<'x, 'y>) -> &'x i64 { m.kids[0usize].kids[0usize].view }"
    {
        echo "pub struct M<'x, 'y> { pub view: &'x i64, pub kids: Vec<N<'x, 'y>> }"
        echo "pub struct N<'x, 'y> { pub view: &'y i64, pub kids: Vec<M<'x, 'y>> }"
        case $variant in
            parent) printf '%s\n' "$view" "$front" ;;
            moved) printf '%s\n' 'pub struct A { pub v: i64 }' 'pub fn a(v: A) -> i64 { v.v }' "$view" "$front" ;;
            swapped) printf '%s\n' "$front" "$other" ;;
        esac
    } >"$work/r-$variant/tree.vva"
    cat >"$work/r-$variant/app.vva" <<'VVA'
use crate::tree::{M, N};
pub fn main() -> i64 {
    let a = 42i64;
    let b = 42i64;
    let m = M { view: &a, kids: vec![N { view: &b, kids: vec![M { view: &a, kids: Vec::new() }] }] };
    *crate::tree::view(&m)
}
VVA
    warm "r-$variant" >"$work/r-$variant.warm"
done
for mode in unit whole; do
    for variant in moved swapped; do
        "$mode" "r-$variant" r-parent --format json --limit 100000 >"$work/r-$variant.$mode.json"
        jq -r '.changes[]|select(.kind=="signature" and (.identity|endswith("view")))|.identity' "$work/r-$variant.$mode.json" >"$work/r-$variant.$mode.view"
    done
    test ! -s "$work/r-moved.$mode.view"
    test "$(wc -l <"$work/r-swapped.$mode.view")" = 1
done
unit r-moved r-parent --check-imports >"$work/r-moved.imports"
if unit r-swapped r-parent --check-imports >"$work/r-swapped.imports" 2>&1; then echo 'changed return origin was accepted' >&2; exit 1; fi
grep -F 'E_CERTIFICATE_IMPORT' "$work/r-swapped.imports" | grep -F 'unproved signature or return origin change' >/dev/null
test "$completed" = 12
bash tools/certificate-implication-test.sh "$compiler"
echo "PASS unit certificate changed-set, presence, policy, callbacks and schedule rules expected=12 completed=$completed results=$completed complete"
