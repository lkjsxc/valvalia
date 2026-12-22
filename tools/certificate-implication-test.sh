#!/usr/bin/env bash
# Both requires and ensures use candidate => baseline. Compare the shared
# policy on checked IR and unit receipts, then exercise proof and replay
# directly on both engines. The changed reports must still be complete.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C
compiler=$(realpath "$1")
root=tests/fixtures/certificate-implication
umask 077
mkdir -p target
work=$(mktemp -d "$PWD/target/certificate-implication.XXXXXX")
expected=23 completed=0 phase=setup
finish() {
    if (($? != 0 || completed != expected)); then
        echo "FAIL certificate implication expected=$expected completed=$completed results=$completed failed during $phase fixture=$work" >&2
        exit 1
    fi
    echo "PASS certificate implication expected=$expected completed=$completed results=$completed complete"
    rm -rf "$work"
}
trap finish EXIT
mkdir "$work/store" "$work/replay"
head -c 32 /dev/urandom >"$work/key"
for name in old new nine excluded-old excluded-new; do
    mkdir "$work/$name"
    if [[ $name == nine ]]; then
        sed '1s/8usize/9usize/' "$root/old.vva" >"$work/nine/app.vva"
    else
        cp "$root/$name.vva" "$work/$name/app.vva"
    fi
    cat >"$work/$name/units.vva" <<'MANIFEST'
const UNITS: &[&str] = &["app=app.vva"];
const DEPENDS: &[&str] = &[];
const ENTRY: &str = "app::main";
MANIFEST
    # Replay exactly the authored pairs. Unit comparisons still load the library.
    "$compiler" ir app.vva --source-dir "$work/$name" --no-library \
        --no-store -o "$work/replay/$name.vvair"
done

compare() {
    local mode=$1 new=$2 old=$3 limit=$4 status=0
    local out=$work/$mode-$new-$limit sequent digest
    phase=$mode-$new-$limit
    if [[ $mode == whole ]]; then
        set -- "$work/replay/$new.vvair" --against "$work/replay/$old.vvair" --no-store
    else
        set -- units.vva --against units.vva --unit-builds --source-dir "$work/$new" \
            --against-source-dir "$work/$old" --library-dir "$PWD/library" --against-library-dir "$PWD/library" \
            --store "$work/store" --store-key "$work/key"
    fi
    "$compiler" certificate "$@" --policy --format note-json --limit "$limit" \
        >"$out.json" 2>"$out.err" || status=$?
    if [[ $limit == 0 ]]; then
        jq -e '.counts.omitted>0 and .changes==[]' "$out.json" >/dev/null
        cmp "$out.err" "$work/$mode-$new-10000.err"
    else
        jq -e '.counts.omitted==0 and (.changes|length)>0 and .impact.affected.omitted==0
            and .impact.unaffected.omitted==0 and .impact.unknown.omitted==0' "$out.json" >/dev/null
        if [[ $mode == unit ]]; then
            sed 's/"ir:app::/"ir:/' "$out.err" | cmp - "$work/whole-$new-$limit.err"
        fi
    fi
    case $new in
        new)
            [[ $status == 0 && ! -s $out.err ]]
            jq -e '.counts.by_kind.requires==13 and .counts.by_kind.ensures==4' "$out.json" >/dev/null ;;
        old)
            [[ $status == 1 && $(wc -l <"$out.err") == 13 ]]
            [[ $(grep -c '^E_CERTIFICATE_POLICY .* refuted ' "$out.err") == 13 ]]
            grep -Fq 'offset" changed=ensures refuted p0:left=0 result=0' "$out.err"
            grep -Fq 'both" changed=ensures refuted p0:left=0 p1:right=1 result=0' "$out.err"
            grep -Fq 'flags" changed=requires refuted p0:a=true p1:b=false' "$out.err" ;;
        nine)
            [[ $status == 1 && $(wc -l <"$out.err") == 1 ]]
            grep -Fq 'depth" changed=requires refuted p0:depth=9' "$out.err" ;;
        excluded-new)
            [[ $status == 1 && $(wc -l <"$out.err") == 9 ]]
            sequent='valvalia-sequent 1 params usize usize usize result usize premise'
            sequent+=' [ param:0 param:1 binary:<=:0:1 param:1 param:2 binary:<=:3:4 binary:&&:2:5 ]'
            sequent+=' goal [ param:0 param:2 binary:<=:0:1 ]'
            digest=$(printf '%s' "$sequent" | sha256sum)
            grep -F 'transitive" changed=requires unproved no single-atom' "$out.err" |
                grep -Fq "sha256=${digest%% *} sequent=$sequent"
            grep -Fq 'incomplete" changed=requires unproved no single-atom' "$out.err"
            grep -Fq 'cross" changed=ensures refuted p0:n=0 result=0' "$out.err"
            grep -Fq 'position" changed=requires refuted p0:a=9 p1:b=0' "$out.err"
            grep -Fq 'equality" changed=requires unproved boolean comparison' "$out.err"
            grep -Fq 'boolean" changed=ensures unproved boolean result' "$out.err"
            grep -Fq 'constant" changed=requires refuted {}' "$out.err"
            grep -Fq 'changed" changed=requires unproved signature change' "$out.err"
            grep -Fq 'removed" changed=requires unproved removed function' "$out.err"
            if [[ $limit == 0 ]]; then
                # The same positional proof discharges only transitive. All
                # other refusals survive in both whole and unit comparisons.
                local key
                key=$(sed -n 's/.*transitive" .* proofs=\([^ ]*\) .*/\1/p' "$out.err")
                printf 'valvalia-proof 1\n%s\nsum 3 8 1 9 1 10 1\n' "$key" >"$out.proof"
                status=0
                "$compiler" certificate "$@" --policy --format note-json --limit 0 --proof "$out.proof" \
                    >"$out.proved.json" 2>"$out.proved.err" || status=$?
                [[ $status == 1 ]]
                grep -v 'transitive" changed=requires' "$out.err" | cmp - "$out.proved.err"
                completed=$((completed+1))
            fi ;;
    esac
    completed=$((completed+1))
}
for mode in whole unit; do
    for limit in 10000 0; do
        compare "$mode" new old "$limit"
        compare "$mode" old new "$limit"
        compare "$mode" nine old "$limit"
        compare "$mode" excluded-new excluded-old "$limit"
    done
done
# Refactor still requires whole checked equivalence, even after a policy proof.
phase=refactor
status=0
"$compiler" certificate "$work/replay/new.vvair" --against "$work/replay/old.vvair" \
    --refactor --no-store --limit 0 >"$work/refactor.out" 2>"$work/refactor.err" || status=$?
[[ $status == 1 ]]
grep -Fq 'depth" changed=requires checked meaning changed under --refactor' "$work/refactor.err"
completed=$((completed+1))

phase=closure
sh tools/harness-closure.sh "$root/replay.vva" "$work/replay" main.vva \
    implication=meaning/implication counterexample=meaning/counterexample
replay() {
    local engine=$1 entry=$2 expected_value=$3 actual
    phase=$engine-$entry
    actual=$("$compiler" run main.vva --source-dir "$work/replay" --library-dir "$PWD/library" \
        --entry "$entry" --engine "$engine" --no-store)
    echo "engine=$engine entry=$entry expected=$expected_value actual=$actual"
    [[ $actual == "$expected_value" ]]
    completed=$((completed+1))
}
for engine in native interpreter; do replay "$engine" main 1068; done
# Deleting just this comparison must admit depth=9 with the evaluated
# counterexample unchanged. The original main already required refusal.
phase=mutation
predicate=' || self.high > old.high'
[[ $(grep -Fc "$predicate" "$work/replay/implication.vva") == 1 ]]
sed -i "s/$predicate//" "$work/replay/implication.vva"
for engine in native interpreter; do replay "$engine" off_by_one true; done
