#!/bin/sh
# Ancestry join Slice 1: Lean proofs, complete theorem/axiom audit and
# file-bound fixture packets. Lean elaboration only; no compiler build.
set -eu
cd "$(dirname "$0")/.."
lean=${LEAN:-lean}
case "$("$lean" --version)" in
    "Lean (version 4.19.0,"*) ;;
    *) echo "expected Lean 4.19.0" >&2; exit 1 ;;
esac

sources='formal/AncestryJoin.lean
formal/AncestryGhost.lean
formal/AncestryJoinSound.lean
formal/AncestryJoinControls.lean
formal/ancestry-join/Bindings.lean'
fixtures=formal/ancestry-join/fixtures

mkdir -p target
tmp=$(mktemp -d "$PWD/target/ancestry-join.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
export LEAN_PATH="$tmp"

# 1. Proof-escape scan of every proof source. This complements the
#    transitive axiom audit below; it does not replace it.
escapes='sorry|admit|axiom|native_decide|implemented_by|extern|unsafe|ofReduceBool|decide \+native|Lean\.trustCompiler'
scan() {
    if grep -nwE "$escapes" "$@" >&2; then return 1; fi
    return 0
}
# shellcheck disable=SC2086
scan $sources || { echo "proof escape in ancestry join sources" >&2; exit 1; }
for escape in 'sorry' 'axiom bad : False' 'native_decide' '@[implemented_by f]' \
        '@[extern "c"]' 'unsafe def f' 'admit'; do
    cp formal/AncestryJoinSound.lean "$tmp/Escape.lean"
    printf '%s\n' "$escape" >> "$tmp/Escape.lean"
    if scan "$tmp/Escape.lean" 2>/dev/null; then
        echo "escape scan missed: $escape" >&2; exit 1
    fi
done

# 2. Complete-log axiom audit: the shared parser (wrapped lists, allowlist
#    propext/Quot.sound, forbidden names, malformed lists) plus an exact
#    inventory, so an empty, partial or duplicated log cannot pass.
theorems='prefixB_iff
containsOrigin_sound
overlapsB_false_disjoint
covers_permit_cell
along_permission_sound
vacuous_parents_sound
join_parent_left_sound
join_parent_right_sound
join_restrictions_le
join_state_ok
join_certificate_sound
parent_exemption_sound
incoming_restrictions_preserved
flattening_counterexample
retired_footprint_counterexample
active_vacuity_counterexample
retired_vacuity_counterexample
genuine_vacuity_positive
disjoint_support_positive
bind_joins_sound
retired_mode_counterexample
operand_swap_sound
regrouping_sound
flattening_finite
retired_footprint_finite
active_vacuity_finite
vacuity_finite
disjoint_finite
representsB_sound
checkPackets_accepted
shape_controls
weak_representation_counterexample'
expected=$(printf '%s\n' "$theorems" | wc -l)
audit() {
    awk -f formal/check-axiom-log.awk "$1" || return 1
    records=$(grep -c "^'" "$1" || true)
    [ "$records" -eq "$expected" ] || { echo "axiom audit: $records records, expected $expected" >&2; return 1; }
    for theorem in $theorems; do
        count=$(grep -c "^'Vva\.AncestryJoin\.$theorem' " "$1" || true)
        [ "$count" -eq 1 ] || { echo "axiom audit: $theorem reported $count times" >&2; return 1; }
    done
}
refuse_audit() {
    if audit "$1" 2>/dev/null; then echo "axiom audit accepted $2" >&2; exit 1; fi
}

compile() {
    "$lean" -DwarningAsError=true -o "$tmp/$1.olean" "$2" > "$tmp/$1.log" 2>&1 || {
        cat "$tmp/$1.log" >&2; exit 1; }
    awk -f formal/check-axiom-log.awk "$tmp/$1.log"
}
compile AncestryJoin formal/AncestryJoin.lean
compile AncestryGhost formal/AncestryGhost.lean
compile AncestryJoinSound formal/AncestryJoinSound.lean
compile AncestryJoinControls formal/AncestryJoinControls.lean
compile Bindings formal/ancestry-join/Bindings.lean

{
    printf '%s\n' 'import AncestryJoinControls' 'import Bindings'
    for theorem in $theorems; do
        printf '#print axioms Vva.AncestryJoin.%s\n' "$theorem"
    done
} > "$tmp/Audit.lean"
"$lean" -DwarningAsError=true "$tmp/Audit.lean" > "$tmp/axioms"
audit "$tmp/axioms"

# Audit regressions: each must be refused.
: > "$tmp/empty"
refuse_audit "$tmp/empty" 'an empty log'
sed '1d' "$tmp/axioms" > "$tmp/partial"
refuse_audit "$tmp/partial" 'a partial log'
{ cat "$tmp/axioms"; head -n 1 "$tmp/axioms"; } > "$tmp/duplicate"
refuse_audit "$tmp/duplicate" 'a duplicated record'
{ sed '1d' "$tmp/axioms"; printf "'Vva.AncestryJoin.prefixB_iff' depends on axioms: [propext, Classical.choice]\n"; } > "$tmp/choice"
refuse_audit "$tmp/choice" 'Classical.choice'
{ sed '1d' "$tmp/axioms"; printf "'Vva.AncestryJoin.prefixB_iff' depends on axioms: [propext,\n sorryAx]\n"; } > "$tmp/wrapped"
refuse_audit "$tmp/wrapped" 'a wrapped forbidden axiom'
{ sed '1d' "$tmp/axioms"; printf "'Vva.AncestryJoin.prefixB_iff' depends on axioms: [propext\n"; } > "$tmp/unterminated"
refuse_audit "$tmp/unterminated" 'an unterminated list'
{ sed '1d' "$tmp/axioms"; printf "'Vva.AncestryJoin.prefixB_iff' depends on axioms: [propext,, Quot.sound]\n"; } > "$tmp/malformed"
refuse_audit "$tmp/malformed" 'a malformed list'
{ sed '1d' "$tmp/axioms"; printf "'Vva.AncestryJoin.prefixB_iff' depends on axioms: [Vva.unlisted]\n"; } > "$tmp/unlisted"
refuse_audit "$tmp/unlisted" 'an unlisted axiom'
{ cat "$tmp/axioms"; printf "'Vva.AncestryJoin.extra' does not depend on any axioms\n"; } > "$tmp/extra"
refuse_audit "$tmp/extra" 'an unexpected record'

# 3. File bindings. Each capture names its IR by prefix and its expected
#    outcome by suffix; Lean's kernel must reduce the binder to exactly that
#    outcome, and accepted captures instantiate `bind_joins_sound`.
quote() {
    "$lean" --run formal/QuoteIR.lean "$1" "$tmp/$2.lean" Bindings "$2"
    compile "$2" "$tmp/$2.lean"
}
outcome_of() {
    case "$1" in
        *.accept.capture) echo '.accepted' ;;
        *.rejected-*.capture) n=${1##*.rejected-}; echo "(.rejected ${n%.capture})" ;;
        *.context-*.capture) n=${1##*.context-}; echo "(.contextMismatch ${n%.capture})" ;;
        *.not-consumed-*.capture) n=${1##*.not-consumed-}; echo "(.notConsumed ${n%.capture})" ;;
        *.census.capture) echo '.censusMismatch' ;;
        *.malformed.capture) echo '.malformedPacket' ;;
        *.ir-refused.capture) echo '.irRefused' ;;
        *) echo "unclassified capture $1" >&2; return 1 ;;
    esac
}
ident() { printf 'AJ_%s' "$(printf '%s' "$1" | tr -c 'A-Za-z0-9\n' '_')"; }

# Generated negatives derived from the accepted captures, each differing in
# one respect: grammar violations and an IR outside the supported control.
accept=$fixtures/join_support_flatten.accept.capture
gen=$tmp/generated
mkdir -p "$gen"
cp "$fixtures/join_support_flatten.vvair" "$gen/join_support_flatten.vvair"
{ cat "$accept"; echo 'X'; } > "$gen/join_support_flatten.trailing.malformed.capture"
sed 's/^ANCESTRY_JOIN_1 /ANCESTRY_JOIN_2 /' "$accept" > "$gen/join_support_flatten.version.malformed.capture"
sed 's/ J 0 7 6 3 / J 0 07 6 3 /' "$accept" > "$gen/join_support_flatten.leading-zero.malformed.capture"
sed 's/ END$//' "$accept" > "$gen/join_support_flatten.truncated.malformed.capture"
grep '^#' "$accept" > "$gen/join_support_flatten.empty.malformed.capture"
sed 's/^ANCESTRY_JOIN_1 G 2 D P 2 0 1 /ANCESTRY_JOIN_1 G 2 D P 2 0 2 /' "$accept" > "$gen/join_support_flatten.bad-bool.malformed.capture"
for f in "$gen"/*.malformed.capture; do
    cmp -s "$f" "$accept" && { echo "generated mutant equals the original: $f" >&2; exit 1; }
done
sed 's/^@2:1 if 0$/@2:1 loop/' "$fixtures/join_support_flatten.vvair" > "$gen/join_loop.vvair"
cmp -s "$gen/join_loop.vvair" "$fixtures/join_support_flatten.vvair" && { echo 'loop mutant unchanged' >&2; exit 1; }
cp "$accept" "$gen/join_loop.refused.ir-refused.capture"

checks=0
for capture in "$fixtures"/*.capture "$gen"/*.capture; do
    name=${capture##*/}
    stem=${name%%.*}
    ir=${capture%/*}/$stem.vvair
    [ -f "$ir" ] || { echo "missing IR for $name" >&2; exit 1; }
    outcome=$(outcome_of "$name")
    irmod=$(ident "$stem.vvair"); capmod=$(ident "$name")
    [ -f "$tmp/$irmod.olean" ] || quote "$ir" "$irmod"
    quote "$capture" "$capmod"
    {
        printf 'import %s\nimport %s\nset_option maxRecDepth 16384\n' "$irmod" "$capmod"
        printf 'open Vva.AncestryJoin\n'
        printf 'theorem bound : bindCapture %s.rows %s.rows = %s := by decide +kernel\n' \
            "$irmod" "$capmod" "$outcome"
        if [ "$outcome" = '.accepted' ]; then
            printf 'example := bind_joins_sound bound\n'
        fi
        printf '#print axioms bound\n'
    } > "$tmp/Check_$capmod.lean"
    "$lean" -DwarningAsError=true "$tmp/Check_$capmod.lean" > "$tmp/Check_$capmod.log" 2>&1 || {
        cat "$tmp/Check_$capmod.log" >&2; echo "fixture $name did not reach $outcome" >&2; exit 1; }
    awk -f formal/check-axiom-log.awk "$tmp/Check_$capmod.log"
    checks=$((checks + 1))
done

# Harness control: a wrong expected outcome must fail to elaborate.
capmod=$(ident join_support_flatten.flat-union.rejected-0.capture)
irmod=$(ident join_support_flatten.vvair)
printf 'import %s\nimport %s\nset_option maxRecDepth 16384\nopen Vva.AncestryJoin\ntheorem bound : bindCapture %s.rows %s.rows = .accepted := by decide +kernel\n' \
    "$irmod" "$capmod" "$irmod" "$capmod" > "$tmp/Wrong.lean"
if "$lean" -DwarningAsError=true "$tmp/Wrong.lean" > "$tmp/Wrong.log" 2>&1; then
    echo 'a rejected capture elaborated as accepted' >&2; exit 1
fi

echo "ok ancestry join: $expected audited results, $checks bound captures, escape and audit controls"
