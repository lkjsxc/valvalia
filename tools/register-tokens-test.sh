#!/usr/bin/env bash
# Put a register fault back into the compiler's own source and require a refusal.
#
# Two sequences of the native backend own their registers as linear values
# (src/native/held.vva): `emit_arguments`, the entry of a function, and
# `intrinsic_rc_take`. Each case appends a copy of one sequence with one exact
# text replaced. A single `check src/main.vva` then reads every copy, since the
# checker reports each body that it refuses.
#
#     bash tools/register-tokens-test.sh [COMPILER]
#     bash tools/register-tokens-test.sh COMPILER --control drift|result
#
# The gate runs the first form. A faulty copy must get the stated code at the
# stated line and nothing else may be reported. The last case is two copies
# with independent steps in another order. They must get no diagnostic.
#
# A control builds a compiler from the stored seed with a fault that no token can
# refuse when the compiler is built, because it depends on the program compiled.
# The built compiler must refuse the program instead of emitting it.
# `drift`: the entry copies an empty parameter again, as 2df676a0 did, while the
# allocator leaves another parameter in the register that the copy writes.
# `result`: `rc_take` treats a value that is not a scalar as one without bytes.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
control=
case "${2-}:${3-}" in
    :) ;;
    --control:drift|--control:result) control=$3 ;;
    *) echo "usage: $0 [COMPILER [--control drift|result]]" >&2; exit 2 ;;
esac
root=$PWD
mkdir -p target
work=$(mktemp -d "$root/target/register-tokens.XXXXXX")
trap 'status=$?; if ((status)); then echo "register tokens evidence: $work" >&2; else rm -rf -- "$work"; fi' EXIT
entry=src/native.vva
take=src/native/intrinsics.vva
mkdir "$work/tree"
cp -R src library "$work/tree/"

if [[ -n $control ]]; then
    # Replace one exact text in the copied source. Drift fails the control.
    edit() {
        NEEDLE=$2 REPLACEMENT=$3 perl -0777 -i -pe '
            my $count = () = /\Q$ENV{NEEDLE}\E/g;
            die "drift: $ARGV holds the expected text $count times\n" unless $count == 1;
            s/\Q$ENV{NEEDLE}\E/$ENV{REPLACEMENT}/;
        ' "$work/tree/$1"
    }
    if [[ $control == drift ]]; then
        edit "$entry" '        !storage.scalar && storage.bytes != 0 && !self.indirect[index]' \
            '        !storage.scalar && !self.indirect[index]'
        case=tests/conformance/pass/empty_array_parameters.vva
        want="native entry needs a register in which a parameter stays"
    else
        edit "$take" 'block, result) = if bytes == 0 {' 'block, result) = if bytes == 0 || !scalar {'
        case=tests/conformance/rc/unique_layouts.vva
        want="native operation ends without its result"
    fi
    gzip -dc seed/valvalia.gz >"$work/seed"
    chmod 700 "$work/seed"
    # A seed older than --stack-bytes refuses the option (tools/bootstrap.sh).
    stack=()
    case $("$work/seed" 2>&1 || true) in *--stack-bytes*) stack=(--stack-bytes 4294967296) ;; esac
    (cd "$work/tree" && "$work/seed" build src/main.vva --runtime-source library/runtime.vva \
        --inline-limit 64 "${stack[@]}" --no-store -o "$work/faulty")
    if "$work/faulty" test "$case" >"$work/control.out" 2>&1; then
        echo "$control: the faulty compiler emitted $case" >&2
        exit 1
    fi
    grep -Fq "E_EMIT $want" "$work/control.out" || { head -n 20 "$work/control.out" | cut -c1-300 >&2; exit 1; }
    "$compiler" test "$case" >"$work/sound.out" 2>&1 || { head -n 20 "$work/sound.out" | cut -c1-300 >&2; exit 1; }
    echo "ok $control refused when the program is compiled: E_EMIT $want"
    echo "register tokens control: expected 1, completed 1, complete"
    exit 0
fi

# copy.pl FILE KIND NAME MARKER NEEDLE REPLACEMENT...: append the sequence as NAME
# with each exact text replaced once. Print its first line, its last line and
# the line of MARKER, or zero where MARKER is empty.
cat >"$work/copy.pl" <<'EOF'
use strict;
use warnings;
my ($file, $kind, $name, $marker, @edits) = @ARGV;
open(my $in, "<", $file) or die "$file: $!\n";
my $text = do { local $/; <$in> };
close($in);
my ($open, $close, $function) = $kind eq "entry"
    ? ("fn emit_arguments(\n", "\n}\n", "emit_arguments")
    : ("    fn intrinsic_rc_take(", "\n    }\n", "intrinsic_rc_take");
my $start = index($text, $open);
die "drift: $file has no $function\n" if $start < 0 || index($text, $open, $start + 1) >= 0;
my $end = index($text, $close, $start);
die "drift: $function does not end\n" if $end < 0;
my $copy = substr($text, $start, $end + length($close) - $start);
$copy =~ s/\Q$function\E\(/${function}_$name(/ or die "drift: $function is not named\n";
while (@edits) {
    my ($needle, $replacement) = splice(@edits, 0, 2);
    my $count = () = $copy =~ /\Q$needle\E/g;
    die "drift: $function holds the expected text of $name $count times\n" unless $count == 1;
    $copy =~ s/\Q$needle\E/$replacement/;
}
$text .= "\n" unless $text =~ /\n\z/;
my $first = ($text =~ tr/\n//) + 1;
if ($kind ne "entry") { $copy = "impl Body<'_> {\n$copy}\n"; }
my $last = $first + ($copy =~ tr/\n//) - 1;
my $line = 0;
if ($marker ne "") {
    my @lines = split(/\n/, $copy);
    my @found = grep { index($lines[$_], $marker) >= 0 } 0 .. $#lines;
    die "drift: the marker of $name is on " . scalar(@found) . " lines\n" unless @found == 1;
    $line = $first + $found[0];
}
open(my $out, ">", $file) or die "$file: $!\n";
print $out $text, $copy;
close($out) or die "$file: $!\n";
print "$first $last $line\n";
EOF

expected=()
quiet=()
# fault LABEL KIND MARKER CODE REASON NEEDLE REPLACEMENT...: the check reports
# CODE with REASON at the line of MARKER in this copy.
fault() {
    local label=$1 kind=$2 marker=$3 code=$4 reason=$5 file=$entry lines first last line
    shift 5
    [[ $kind == entry ]] || file=$take
    lines=$(perl "$work/copy.pl" "$work/tree/$file" "$kind" "${label//-/_}" "$marker" "$@")
    read -r first last line <<<"$lines"
    expected+=("$label"$'\t'"$file"$'\t'"$line"$'\t'"$code"$'\t'"$reason")
}
# twin KIND NAME NEEDLE REPLACEMENT...: the check reports nothing in this copy.
twin() {
    local kind=$1 name=$2 file=$entry lines first last line
    shift 2
    [[ $kind == entry ]] || file=$take
    lines=$(perl "$work/copy.pl" "$work/tree/$file" "$kind" "$name" "" "$@")
    read -r first last line <<<"$lines"
    quiet+=("$file"$'\t'"$first"$'\t'"$last")
}

finish='    entry.finish(rdi, rsi, rdx, rcx, r8, r9, rax, r11);'
target='                let target = to.frame_address(&mut entry, slots[index]);'
source='                let source = from.frame_load(&mut entry, incoming[index]);'
spill='                let (value, rsi) = rax.load_width_from_last(&mut step, from, 0, bytes as u8, signed);
                let (rax, value) = value.spill_result(&mut step, value_slot);
                (rax, rcx, rdx, rsi, rdi, r8, r11, block, held::Outcome::Scalar(value))'
reload='        let block = block.reload(&mut step, rdi);'
zero='        let zero = rax.immediate(&mut step, 0);'
call='        let all = step.call_unless(weak, 5, release, block, rcx, rdx, rsi, r8, r9, r10, r11);'

# The two faults that reached main. The entry copy of 2df676a0, as it was written
# then, before the arguments are finished.
fault entry-copy-2df676a0 entry 'a.lea(DI, BP, slots[index]); // 2df676a0' \
    E_BORROW 'exclusive borrow held by entry.a' "$finish" '    for index in 0..function.params {
        let storage = layout.storage(function.locals[index].ty);
        if !storage.scalar && !arguments.indirect[index] {
            a.lea(DI, BP, slots[index]); // 2df676a0
            a.load(SI, BP, incoming[index]);
            let start = if a.copy_sites_enabled() { a.bytes.len() } else { 0usize };
            copy_bytes(a, p, storage.bytes);
            if a.copy_sites_enabled() {
                record_copy(a, program, function_index, !0usize, index, start, storage.bytes);
            }
        }
    }
'"$finish"
# The result of rc_take kept in a caller-saved register over the release call.
fault take-result-kept-over-call take '// result stays in RCX' \
    E_MOVE 'rcx is uninitialized or moved' "$spill" \
    '                let (result, rsi) = rcx.load_width_from_last(&mut step, from, 0, bytes as u8, signed);
                (rax, rcx, rdx, rsi, rdi, r8, r11, block, held::Outcome::Nothing) // result stays in RCX'
# The result written to its local before the call, as before 70e35b91.
fault take-result-written-before-call take 'self.write(dst, A); // before the call' \
    E_BORROW 'exclusive borrow held by step.body' "$call" '        self.write(dst, A); // before the call
'"$call"

# A 32-bit write of EDI while RDI holds the address of the block.
fault take-edi-over-live-rdi take '// EDI' \
    E_MOVE 'rdi is uninitialized or moved' "$reload" "$reload"'
        let (block, spent) = rdi.load_width_from_last(&mut step, block, 0, 4u8, false); // EDI'
# A row that writes RDI needs its token, and code outside held.vva cannot make one.
fault entry-private-maker entry 'held::Free::of(DI)' \
    E_PRIVACY 'method of is private' "$target" \
    '                let target = held::Free::of(DI).frame_address(&mut entry, slots[index]);'
fault entry-literal-token entry 'held::Free { reg: DI }' \
    E_OBLIGATION 'only the defining module may access must-consume payload Free.reg' "$target" \
    '                let target = held::Free { reg: DI }.frame_address(&mut entry, slots[index]);'

# An argument that was loaded from the stack and is never read, and a result left out.
fault entry-argument-forgotten entry '    for index in 6 - hidden..function.params {' \
    E_OBLIGATION 'cannot drop argument: live must-consume obligation' \
    '        rax = arguments.settle(&mut entry, index, argument).free(&mut entry);' \
    '        // the argument is never read'
fault take-result-forgotten take 'fn intrinsic_rc_take_take_result_forgotten(' \
    E_OBLIGATION 'cannot drop result: live must-consume obligation' \
    '        step.finish(dst, result, all);' \
    '        step.finish(dst, held::Outcome::Nothing, all); // the result is left out'

# Independent steps in another order: two argument registers, the two addresses
# of a copy, and two registers before the call.
twin entry swapped \
    '    let rsi = arguments.settle(&mut entry, 1 - hidden, rsi);
    let rdx = arguments.settle(&mut entry, 2 - hidden, rdx);' \
    '    let rdx = arguments.settle(&mut entry, 2 - hidden, rdx);
    let rsi = arguments.settle(&mut entry, 1 - hidden, rsi);' \
    "$target
$source" "$source
$target"
twin take swapped "$reload
$zero" "$zero
$reload"

if (cd "$work/tree" && "$compiler" check src/main.vva --library-dir library --no-store) >"$work/check.out" 2>"$work/check.err"; then
    echo "the checker accepted every fault" >&2
    exit 1
fi
cases=0
failed=0
: >"$work/wanted"
for item in "${expected[@]}"; do
    IFS=$'\t' read -r label file line code reason <<<"$item"
    found=$(grep -E "^$file:$line:[0-9]+: $code " "$work/check.err" | grep -F -- "$reason" | head -n 1 || true)
    if [[ -z $found ]]; then
        echo "$label: expected $file:$line: $code ... $reason" >&2
        failed=1
        continue
    fi
    printf '%s\n' "$found" >>"$work/wanted"
    echo "ok $label refused: $found"
    cases=$((cases + 1))
done
# Nothing else is reported, so the copies in another order were accepted.
strays=$(grep -v -F -x -f "$work/wanted" "$work/check.err" | grep -v -E '^src/main\.vva:1:1: E_BLOCKED ' || true)
if [[ -n $strays ]]; then
    echo "the checker also reported:" >&2
    printf '%s\n' "$strays" | head -n 12 | cut -c1-300 >&2
    failed=1
elif ((failed == 0)); then
    for item in "${quiet[@]}"; do
        IFS=$'\t' read -r file first last <<<"$item"
        echo "ok lines $first to $last of $file hold independent steps in another order and are accepted"
    done
    cases=$((cases + 1))
fi

rows=$(grep -c '^    pub(super) fn ' src/native/held.vva)
if ((failed == 0 && cases == 9)); then
    echo "register tokens: expected 9, completed $cases, complete; $rows trusted rows in src/native/held.vva"
else
    echo "register tokens: expected 9, completed $cases, failed" >&2
    exit 1
fi
