#!/usr/bin/env bash
# The gate planner independently regenerates pairs.gz with oracle.py.
# Native shards consume the same pinned bytes without requiring Python.
set -euo pipefail
cd "$(dirname "$0")/.."
export LC_ALL=C
compiler=$(realpath "$1")
root=tests/fixtures/proof-kernel
umask 077
mkdir -p target
work=$(mktemp -d "$PWD/target/proof-kernel.XXXXXX")
expected=16 completed=0 phase=imports
finish() {
    if (($? != 0 || completed != expected)); then
        echo "FAIL proof kernel expected=$expected completed=$completed results=$completed failed during $phase fixture=$work" >&2
        exit 1
    fi
    rm -rf "$work"
    echo "PASS proof kernel expected=$expected completed=$completed results=$completed complete"
}
trap finish EXIT
# Check the entire import list and reject other module paths in expressions.
grep -E '(^|[^[:alnum:]_])(use|mod)[[:space:]]|::[[:space:]]*\{|(crate|super|std)[[:space:]]*::' src/proof.vva >"$work/imports"
diff -u - "$work/imports" <<'IMPORTS'
use crate::ir::{BinaryOp, Function, Program, SpecClause, SpecOp, TypeKind};
use crate::sha256;
IMPORTS
completed=$((completed+1))

phase=cli
mkdir "$work/controls" "$work/matrix"
ir=$work/controls/obligations.vvair
# Keep the indexed obligations independent of concrete library methods.
"$compiler" ir obligations.vva --source-dir "$root" --no-library --no-store -o "$ir"
digest=$("$compiler" proof-digest "$ir" --entry transitive --no-store)
[[ $digest == f677ddbfc53ce96c4ddb48c21cde30e8fa42e3a40a8a3136c90a63facf678280 ]]
printf 'valvalia-proof 1\n%s\nsum 3 8 1 9 1 10 1\n' "$digest" >"$work/transitive"
"$compiler" proof "$ir" --entry transitive --no-store --proof "$work/transitive"
"$compiler" proof obligations.vva --source-dir "$root" --library-dir "$PWD/library" \
    --entry transitive --no-store --proof "$work/transitive"
# Check the proof binding independently of the IR writer.
fields=tests/conformance/ir/spec_field_twin.vvair
for entry in width make; do
    actual=$("$compiler" proof-digest "$fields" --entry "$entry" --no-store)
    case $entry in
        width) binding='slot length 7:&Window
slot unsigned 5:usize
hypothesis param_field:0:0 param_field:0:1 binary:<=:0:1
goal result param_field:0:1 binary:<=:0:1' ;;
        make) binding='slot unsigned 5:usize
slot length 6:Window
goal result_field:0 result_field:1 binary:<=:0:1' ;;
    esac
    want=$(printf 'valvalia-proof 1\n%s\n' "$binding" | sha256sum)
    [[ $actual == "${want%% *}" ]]
done
completed=$((completed+1))
refuse() {
    local reason=$1 status=0
    shift
    "$compiler" proof "$@" --no-store >"$work/out" 2>"$work/err" || status=$?
    [[ $status == 1 && ! -s $work/out ]]
    grep -Fq "$reason" "$work/err"
    completed=$((completed+1))
}
refuse 'E_PROOF stale digest' "$ir" --entry reverse --proof "$work/transitive"
sed "2c$("$compiler" proof-digest "$ir" --entry reverse --no-store)" "$work/transitive" >"$work/reverse"
refuse 'E_PROOF unknown premise' "$ir" --entry reverse --proof "$work/reverse"
sed '0,/param:0/s//param:99/' "$ir" >"$work/bad.vvair"
refuse 'E_CONTRACT' "$work/bad.vvair" --entry transitive --proof "$work/transitive"

replay() {
    local fixture=$1 engine=$2 entry=$3 expected_value=$4 actual
    phase=$fixture-$engine-$entry
    actual=$("$compiler" run main.vva --source-dir "$work/$fixture" --library-dir "$PWD/library" \
        --entry "$entry" --engine "$engine" --no-store)
    echo "$phase expected=$expected_value actual=$actual"
    [[ $actual == "$expected_value" ]]
    completed=$((completed+1))
}
sh tools/harness-closure.sh "$root/controls.vva" "$work/controls"
for engine in native interpreter; do replay controls "$engine" main true; done
mutant() {
    local entry=$1 predicate=$2 replacement=$3
    phase=mutate-$entry
    [[ $(grep -Fc "$predicate" src/proof.vva) == 1 ]]
    sed "s|$predicate|$replacement|" src/proof.vva >"$work/controls/proof.vva"
    if cmp -s src/proof.vva "$work/controls/proof.vva"; then exit 1; fi
    for engine in native interpreter; do replay controls "$engine" "$entry" true; done
}
mutant no_sign 'if weight < 0i128' 'if false'
mutant no_sibling 'pending.push((branch.trail.len(), branch.facts.len(), right));' 'if false { & }'
mutant no_binding 'if digest(program, function, hypotheses, goal) != binding' 'if false'

phase=policy
bash tools/guard-proof-test.sh "$compiler"
completed=$((completed+1))

phase=corpus
sh tools/harness-closure.sh "$root/matrix.vva" "$work/matrix"
# Only the test copy exposes the tree checker for compact interpreter replay.
sed -i 's/^fn refute(/pub fn refute(/' "$work/matrix/proof.vva"
gzip -dc "$root/pairs.gz" >"$work/pairs"
echo "016699306e059398b012969b5589ae8cd64f99c101e8c6f955c5a55ee44e48b8  $work/pairs" | sha256sum -c -
awk -v dir="$work/matrix" '
    BEGIN {name="old.vvair"}
    /^---$/ {name=name=="old.vvair"?"new.vvair":"trees"; next}
    {print > (dir "/" name)}
' "$work/pairs"
sed '/^fn "g00005"/,$d' "$work/matrix/old.vvair" >"$work/matrix/types.vvair"
for side in old new; do "$compiler" check "$work/matrix/$side.vvair" --no-store; done
replay matrix native main 1988
replay matrix interpreter compact 1988
