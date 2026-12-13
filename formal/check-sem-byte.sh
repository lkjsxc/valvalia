#!/bin/sh
# SemByte proof suite: Velvalia Rank 3 semantic-to-byte refinement.
#
#   LEAN=/absolute/path/to/lean-4.19.0/bin/lean sh formal/check-sem-byte.sh
#
# Optional: VELVALIA_COMPILER=target/velvalia additionally rebuilds the
# hand-authored fixture source and requires the checked-in IR and captures to
# be byte-identical (freshness only; the proofs never call the compiler).
#
# Phases: pinned import closure, proof-escape scan (with scanner self-tests),
# required fixture census and identities, isolated warning-as-error build of
# every module in the closure, the 32-name audit through the shared runner,
# type-ascription negative control, and the shared auditor regressions.
set -u

here=$(cd "$(dirname "$0")" && pwd)
root=$(dirname "$here")
out=$root/target/sem-byte
deps=$out/deps
gen=$out/gen
fixtures=$here/sem-byte/fixtures
inventory=$here/sem-byte/inventory.txt

refuse() {
    printf 'sem-byte: %s\n' "$1" >&2
    exit 1
}
step() { printf 'sem-byte: %s\n' "$1"; }

[ -n "${LEAN:-}" ] || refuse "set LEAN to a Lean 4.19.0 executable"
version=$("$LEAN" --version 2>&1) || refuse "cannot run $LEAN"
case $version in
    *"version 4.19.0"*) ;;
    *) refuse "expected Lean 4.19.0, got: $version" ;;
esac

# The one pinned proof-source closure, in build order. Generated modules are
# marked with a leading '+'. Every module may import only earlier modules.
closure='Scalar Native Input Bundle Calls CallInput CallRules PointFacts PointFrames
TransferTable BoundsFacts LendingFacts Lending PointRead IRStepDecode IRStep
IRStepConcrete IRStepConcreteRun LowerArith LowerMachine LowerDecode
LowerParamStorage LowerParamIR ProofEvidence SemByteStorage SemByteMachine
SemByteDecode SemByteIR SemByteSchedule SemByteValidate SemByteBindings
SemByteConcrete SemBytePlanner +SemByteRows +SemByteFixtureData SemByteControls
SemByteInterface'

rm -rf "$out"
mkdir -p "$deps" "$gen" || refuse "cannot create $out"

source_of() {
    case $1 in
        +*) printf '%s/%s.lean' "$gen" "${1#+}" ;;
        *) printf '%s/%s.lean' "$here" "$1" ;;
    esac
}

# Every checked-in SemByte module must be in the closure.
for file in "$here"/SemByte*.lean; do
    module=$(basename "$file" .lean)
    case " $(echo $closure) " in
        *" $module "*) ;;
        *) refuse "module $module is outside the pinned closure" ;;
    esac
done

check_imports() { # check_imports FILE ALLOWED...
    file=$1; shift
    allowed=" $* "
    awk '/^import[ \t]/ { print $2; next } /^[ \t]*$/ || /^\/-/ || /^--/ { next } { exit }' "$file" > "$out/imports.tmp" ||
        refuse "cannot read imports of $file"
    while IFS= read -r imported; do
        case $allowed in
            *" $imported "*) ;;
            *) refuse "$file imports $imported outside the pinned closure" ;;
        esac
    done < "$out/imports.tmp"
}

# ---------------------------------------------------------------------------
# Proof-escape scan. Comments and string/char literals are removed first so
# that negative log fixtures and documentation do not masquerade as escapes;
# `decide +native` is matched across whitespace and line breaks.
strip_lean() {
    awk '
    BEGIN { depth = 0; instr = 0 }
    {
        line = $0; n = length(line); o = ""; i = 1
        while (i <= n) {
            c = substr(line, i, 1); d = substr(line, i, 2)
            if (depth > 0) {
                if (d == "/-") { depth++; i += 2; continue }
                if (d == "-/") { depth--; i += 2; continue }
                i++; continue
            }
            if (instr) {
                if (c == "\\") { i += 2; continue }
                if (c == "\"") { instr = 0; o = o " " }
                i++; continue
            }
            if (d == "/-") { depth = 1; i += 2; continue }
            if (d == "--") break
            if (c == "\"") { instr = 1; i++; continue }
            if (c == "\047") {
                p = (i > 1) ? substr(line, i - 1, 1) : " "
                if (p !~ /[A-Za-z0-9_.!?\047]/) {
                    if (substr(line, i + 1, 1) == "\\" && substr(line, i + 3, 1) == "\047") { i += 4; o = o " "; continue }
                    if (substr(line, i + 2, 1) == "\047") { i += 3; o = o " "; continue }
                }
            }
            o = o c; i++
        }
        print o
    }
    END { if (depth > 0 || instr) exit 3 }' "$1"
}

forbidden='sorry|axiom|native_decide|implemented_by|extern|unsafe|ofReduceBool|ofReduceNat|trustCompiler|skipKernelTC|reduceBool|reduceNat'

scan_file() { # scan_file FILE -> 0 clean, 1 escape, 2 error
    stripped=$out/scan.tmp
    strip_lean "$1" > "$stripped" || { printf 'sem-byte: cannot strip %s\n' "$1" >&2; return 2; }
    grep -nwE "$forbidden" "$stripped" > "$out/scan.hits"
    status=$?
    case $status in
        0) sed "s|^|$1: |" "$out/scan.hits" >&2; return 1 ;;
        1) ;;
        *) printf 'sem-byte: grep failed with status %s on %s\n' "$status" "$1" >&2; return 2 ;;
    esac
    tr '\n\r\t' '   ' < "$stripped" > "$out/scan.flat" || return 2
    grep -E 'decide[[:space:]]*\+[[:space:]]*native|native[[:space:]]*:=[[:space:]]*true|@\[[[:space:]]*(extern|implemented_by)' \
        "$out/scan.flat" > /dev/null
    status=$?
    case $status in
        0) printf 'sem-byte: native decision or attribute escape in %s\n' "$1" >&2; return 1 ;;
        1) return 0 ;;
        *) printf 'sem-byte: grep failed with status %s on %s\n' "$status" "$1" >&2; return 2 ;;
    esac
}

expect_scan() { # expect_scan STATUS LABEL FILE
    scan_file "$3" 2> "$out/scan.err"
    got=$?
    [ "$got" -eq "$1" ] || { cat "$out/scan.err" >&2; refuse "scanner self-test $2: expected status $1, got $got"; }
}

step "scanner self-tests"
t=$out/scan-tests
mkdir -p "$t"
printf 'theorem a : True := by\n  sorry\n' > "$t/sorry.lean"
expect_scan 1 sorry "$t/sorry.lean"
printf 'theorem a : 1 = 1 := by decide\n  +native\n' > "$t/native.lean"
expect_scan 1 decide-native-across-lines "$t/native.lean"
printf 'theorem a : 1 = 1 := by decide\t+   native\n' > "$t/native2.lean"
expect_scan 1 decide-native-whitespace "$t/native2.lean"
printf 'theorem a : 1 = 1 := by native_decide\n' > "$t/nd.lean"
expect_scan 1 native_decide "$t/nd.lean"
printf '@[extern "f"] def f : Nat := 0\n' > "$t/extern.lean"
expect_scan 1 extern "$t/extern.lean"
printf 'axiom bad : False\n' > "$t/axiom.lean"
expect_scan 1 axiom "$t/axiom.lean"
printf 'unsafe def g : Nat := 0\n' > "$t/unsafe.lean"
expect_scan 1 unsafe "$t/unsafe.lean"
printf '/- sorry /- nested native_decide -/ axiom -/\n-- unsafe extern\ndef s : String := "sorry %s" ++ "decide +native"\ndef c : Char := %s"%s\ndef ok : Nat := 1\n' \
    "$(printf '\134"')" "$(printf "'")" "$(printf "'")" > "$t/clean.lean"
expect_scan 0 comments-and-literals "$t/clean.lean"
printf 'def a : Nat := 0 /- unterminated\n' > "$t/open.lean"
expect_scan 2 unterminated-comment "$t/open.lean"
expect_scan 2 missing-file "$t/does-not-exist.lean"

step "import closure and escape scan"
seen=''
for module in $closure; do
    file=$(source_of "$module")
    name=${module#+}
    case $module in
        +*) ;;
        *)
            [ -f "$file" ] || refuse "missing closure module $file"
            if [ "$name" = Scalar ]; then check_imports "$file" Init; else check_imports "$file" $seen; fi
            scan_file "$file" || refuse "proof escape or scan error in $file"
            ;;
    esac
    seen="$seen $name"
done

# ---------------------------------------------------------------------------
step "fixture census and identities"
required='add2 pick_a pick_b pressure pressure_sum'
census() { # census CAPTURES_FILE -> exact required capture set, each with a packet
    awk -v req="$required" '
        BEGIN { n = split(req, r, " "); for (i = 1; i <= n; i++) need[r[i]] = 1 }
        $1 == "capture" { if ($2 in got) dup = 1; got[$2] = 1; count++ }
        END {
            for (k in need) if (!(k in got)) { print "missing required fixture " k > "/dev/stderr"; bad = 1 }
            for (k in got) if (!(k in need)) { print "unexpected fixture " k > "/dev/stderr"; bad = 1 }
            if (dup) { print "duplicate fixture" > "/dev/stderr"; bad = 1 }
            exit bad
        }' "$1" || return 1
    for name in $required; do
        [ -f "$fixtures/$name.packet" ] || { echo "missing packet for $name" >&2; return 1; }
    done
}
census "$fixtures/captures.txt" || refuse "required fixture census failed"
grep -v '^capture pressure_sum ' "$fixtures/captures.txt" > "$out/census-missing.txt"
if census "$out/census-missing.txt" 2> /dev/null; then refuse "census accepted a missing pressure_sum fixture"; fi

sha256sum "$fixtures/sem-byte.vvair" | cut -c1-64 > "$gen/irsha" || refuse "cannot hash IR"
printf '%s\n' "$fixtures" > "$gen/pdir"
awk '$1 == "capture" { name = $2; sha = $11; next }
     $1 == "bytes" { print name, sha, $2 }' "$fixtures/captures.txt" |
while read -r name sha hex; do
    got=$(printf '%s' "$hex" | xxd -r -p | sha256sum | cut -c1-64)
    [ "$got" = "$sha" ] || { echo "function byte identity mismatch for $name" >&2; exit 1; }
done || refuse "function byte identities do not match captures"

if [ -n "${VELVALIA_COMPILER:-}" ]; then
    step "fixture freshness against $VELVALIA_COMPILER"
    fresh=$out/fresh
    mkdir -p "$fresh"
    cp "$fixtures/sem-byte.vva" "$fresh/sb.vva"
    "$VELVALIA_COMPILER" ir "$fresh/sb.vva" --no-store -o "$fresh/sb.vvair" || refuse "fixture IR build failed"
    sed 's|^source "[^"]*sb.vva"$|source "target/sb/sb.vva"|' "$fresh/sb.vvair" | cmp -s - "$fixtures/sem-byte.vvair" ||
        refuse "checked-in IR differs from a fresh build"
    : > "$fresh/captures.txt"
    for spec in add2:0:add_probe pick_a:2:pick_a_probe pick_b:4:pick_b_probe pressure:6:probe pressure_sum:9:sum; do
        name=${spec%%:*}; rest=${spec#*:}; id=${rest%%:*}; entry=${rest#*:}
        "$VELVALIA_COMPILER" build "$fresh/sb.vvair" --entry "$entry" --no-opt --no-store -o "$fresh/$entry.elf" ||
            refuse "fixture build failed for $entry"
        node "$fixtures/locate-local.mjs" "$name" "$id" "$fresh/$entry.elf" >> "$fresh/captures.txt" ||
            refuse "local locator failed for $entry"
    done
    # The whole-ELF digest (field 10) embeds the build's source path, so it is
    # masked; function bytes, offsets, addresses and function digests must match.
    mask() { awk '$1 == "capture" { $10 = "-" } { print }'; }
    grep -v '^#' "$fixtures/captures.txt" | mask > "$fresh/expected.txt"
    mask < "$fresh/captures.txt" | cmp -s "$fresh/expected.txt" - || refuse "checked-in captures differ from a fresh build"
fi

step "quoting fixtures"
"$LEAN" --run "$here/QuoteIR.lean" "$fixtures/sem-byte.vvair" "$gen/SemByteRows.lean" Init SemByteRows ||
    refuse "IR quotation failed"
awk -f "$fixtures/quote-captures.awk" "$gen/irsha" "$gen/pdir" "$fixtures/captures.txt" > "$gen/SemByteFixtureData.lean" ||
    refuse "capture quotation failed"
for module in SemByteRows SemByteFixtureData; do
    scan_file "$gen/$module.lean" || refuse "proof escape or scan error in generated $module"
done
check_imports "$gen/SemByteRows.lean" Init
check_imports "$gen/SemByteFixtureData.lean" SemByteBindings SemByteRows

# ---------------------------------------------------------------------------
step "building the pinned closure (warningAsError)"
export LEAN_PATH=$deps
for module in $closure; do
    name=${module#+}
    file=$(source_of "$module")
    "$LEAN" -DwarningAsError=true -o "$deps/$name.olean" "$file" > "$out/build-$name.log" 2>&1 ||
        { tail -n 30 "$out/build-$name.log" >&2; refuse "build failed: $name"; }
    case $module in
        SemByte*|ProofEvidence|+*)
            # Proof modules of this suite must build silently.
            if [ -s "$out/build-$name.log" ]; then
                cat "$out/build-$name.log" >&2
                refuse "unexpected output while building $name"
            fi ;;
        *)
            # Pre-existing dependencies may print their own axiom reports;
            # any diagnostic still refuses (warnings are already errors).
            if grep -qE '(^|: )(error|warning)' "$out/build-$name.log"; then
                cat "$out/build-$name.log" >&2
                refuse "diagnostics while building $name"
            fi ;;
    esac
done

step "32-name axiom audit"
printf 'SemByteControls\nSemByteInterface\n' > "$out/audit.imports"
sh "$here/check-axioms.sh" "$out/audit.imports" "$inventory" "$out/audit" || refuse "axiom audit failed"

step "type-ascription negative control"
{
    printf 'import SemByteControls\n'
    printf 'theorem Vva.SemByte.Weak.selected_refinement : True := trivial\n'
    sed -n '/^example : ∀ (rows : List String) (functionId : Nat) (image : Image) (plan : Plan),$/,/@selected_refinement$/p' \
        "$here/SemByteInterface.lean" | awk '/^example/ { buf = "" } { buf = buf $0 "\n" } /@selected_refinement$/ { last = buf } END { printf "%s", last }' |
        sed 's/@selected_refinement$/@Vva.SemByte.Weak.selected_refinement/'
} > "$out/WeakTrue.lean"
grep -q 'Weak.selected_refinement$' "$out/WeakTrue.lean" || refuse "could not build the weakened-theorem control"
sed -i '2a open Vva.SemByte' "$out/WeakTrue.lean"
if "$LEAN" "$out/WeakTrue.lean" > "$out/WeakTrue.log" 2>&1; then
    refuse "a theorem weakened to True passed the type ascription"
fi
grep -q 'type mismatch' "$out/WeakTrue.log" || { cat "$out/WeakTrue.log" >&2; refuse "weakened control failed for the wrong reason"; }

step "shared auditor regressions"
sh "$here/check-axiom-audit-regressions.sh" || refuse "auditor regressions failed"

step "ok: 32 audited results; controls and audit regressions passed"
