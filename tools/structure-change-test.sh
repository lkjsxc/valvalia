#!/usr/bin/env bash
# Written changes and JSON requests that opt in, the three claims they keep and
# the writers row they print as advice. Every expected row below is authored by
# hand from the source beside it, not produced by the engine. A fault that is
# refused, or that the advice finds, comes with the nearby valid change that passes.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=${1:-target/valvalia}
case "$compiler" in /*) ;; *) compiler="$PWD/$compiler";; esac
fixture=$(mktemp -d "$PWD/target/compiler-structure-change.XXXXXX")
trap 'rm -rf "$fixture"' EXIT HUP INT TERM
umask 077
head -c 32 /dev/urandom > "$fixture/key"
cases=0
name=setup

fail() {
    printf 'change case %s: %s\n' "$name" "$*" >&2
    cat "$fixture/out" "$fixture/error" >&2 || true
    exit 1
}
# open DIRECTORY SOURCE LIBRARY: select a project and initialize its writer lock.
open() {
    directory=$1 source=$2
    if [[ $3 == library ]]; then libraries=(--library-dir "$PWD/library")
    elif [[ $3 == own ]]; then libraries=(--library-dir "$1/library")
    else libraries=(--no-library); fi
    "$compiler" edit "$source" --source-dir "$directory" "${libraries[@]}" --no-store \
        --recover --store-key "$fixture/key" > "$fixture/out" 2> "$fixture/error" || { name=$directory; fail 'writer initialization failed'; }
}
# project NAME LIBRARY: a fresh one-file project from standard input.
project() {
    mkdir "$fixture/$1"
    cat > "$fixture/$1/main.vva"
    open "$fixture/$1" main.vva "$2"
}
# change NAME: the change text of the next case, from standard input.
change() { name=$1; form=(--change "$fixture/$name.change"); cat > "$fixture/$name.change"; }
request() { name=$1; form=(--request "$fixture/$name.json"); cat > "$fixture/$name.json"; }
edit() {
    "$compiler" edit "$source" --source-dir "$directory" "${libraries[@]}" --no-store \
        "${form[@]}" "$@" > "$fixture/out" 2> "$fixture/error"
}
state() {
    (cd "$directory" && find . -printf '%P\t%y\t%s\t%m\n' | LC_ALL=C sort \
        && find . -type f -exec sha256sum {} + | LC_ALL=C sort)
}
claims() {
    local file=$1
    shift
    grep '^claim ' "$file" > "$fixture/actual" || true
    if (($#)); then printf '%s\n' "$@" > "$fixture/expected"; else : > "$fixture/expected"; fi
    cmp -s "$fixture/expected" "$fixture/actual"
}
# advice FILE ROW...: one line counts the advised rows that are not PROVEN,
# and a reply without such a row has no such line.
advice() {
    local file=$1 count=0 row
    shift
    for row in "$@"; do
        [[ $row != *' advises=writers verdict='* || $row == *' advises=writers verdict=PROVEN '* ]] || count=$((count + 1))
    done
    grep '^advice ' "$file" > "$fixture/actual" || true
    if ((count)); then printf 'advice claim=writers not-proven=%s refuses=nothing\n' "$count" > "$fixture/expected"; else : > "$fixture/expected"; fi
    cmp -s "$fixture/expected" "$fixture/actual"
}
# account ROW...: the account of the last reply, line for line.
account() {
    grep -h '^account ' "$fixture/out" "$fixture/error" > "$fixture/actual" || true
    printf '%s\n' "$@" > "$fixture/expected"
    cmp -s "$fixture/expected" "$fixture/actual" || fail 'unexpected account'
}
# refuse CODE REASON [CLAIM_ROW ...] [-- GIVE_UP_LINE ...]: an applied change must
# refuse with exactly these rows and lines and leave every byte in place.
refuse() {
    local code=$1 reason=$2
    shift 2
    local expected=()
    while (($#)) && [[ $1 != -- ]]; do expected+=("$1"); shift; done
    if (($#)); then shift; fi
    state > "$fixture/before"
    if edit --store-key "$fixture/key"; then fail 'change was accepted'; fi
    [[ ! -s "$fixture/out" ]] || fail 'refusal wrote a report'
    grep -Fq "$code" "$fixture/error" || fail "expected $code"
    grep -Fq -- "$reason" "$fixture/error" || fail "expected reason $reason"
    claims "$fixture/error" "${expected[@]}" || fail 'unexpected claim rows'
    advice "$fixture/error" "${expected[@]}" || fail 'unexpected advice line'
    grep '^changes ' "$fixture/error" > "$fixture/actual" || true
    if (($#)); then printf '%s\n' "$@" > "$fixture/expected"; else : > "$fixture/expected"; fi
    cmp -s "$fixture/expected" "$fixture/actual" || fail 'unexpected lines to give up'
    state > "$fixture/after"
    cmp -s "$fixture/before" "$fixture/after" || fail 'refusal changed source or writer state'
    cases=$((cases + 1))
    printf 'ok change %s refused\n' "$name"
}
# accept [CLAIM_ROW ...]: a dry run must pass with exactly these rows and change nothing.
# An advised row that is not PROVEN is among them: it refuses nothing.
accept() {
    state > "$fixture/before"
    edit --dry-run --plan-only || fail 'change was refused'
    claims "$fixture/out" "$@" || fail 'unexpected claim rows'
    advice "$fixture/out" "$@" || fail 'unexpected advice line'
    grep -q 'mode=dry-run' "$fixture/out" || fail 'missing dry-run report'
    state > "$fixture/after"
    cmp -s "$fixture/before" "$fixture/after" || fail 'dry run changed source or writer state'
    cases=$((cases + 1))
    printf 'ok change %s accepted\n' "$name"
}
# apply: publish the change of the present case.
apply() {
    edit --store-key "$fixture/key" || fail 'apply was refused'
    grep -q 'mode=apply' "$fixture/out" || fail 'missing apply report'
    cases=$((cases + 1))
    printf 'ok change %s applied\n' "$name"
}
# Decode the machine rows independently and compare them to the same authored
# expectations as the written change. Each pair alters one function.
json_rows() {
    perl -MJSON::PP - "$1" "$2" <<'PERL'
use strict;
use warnings;
my ($file, $instance) = @ARGV;
open my $input, '<', $file or die $!;
my $json = JSON::PP->new->canonical;
my $expected = $json->encode(length($instance) ? [$instance] : []);
while (<$input>) {
    next unless s/^claim-json //;
    my $row = decode_json($_);
    die "wrong version" unless $row->{version} == 1;
    for my $side (qw(before after)) {
        die "wrong checked instances" unless $json->encode($row->{$side}) eq $expected;
    }
    my $block = $row->{obligation} eq 'keeps' && $row->{verdict} ne 'PROVEN';
    die "wrong publication decision" unless $json->encode($row->{blocks}) eq ($block ? 'true' : 'false');
    print "claim ", $json->encode($row->{subject}), " $row->{obligation}=$row->{claim} verdict=$row->{verdict} level=checked-ir";
    print " asks=$row->{asks}" if exists $row->{asks};
    print " $row->{detail}";
    for my $key (qw(lost-input lost-promise)) {
        print " $key=", $json->encode($row->{$key}) if exists $row->{$key};
    }
    print "\n";
}
PERL
}
# Preview and apply the same request on identical copies including writer state.
# Leave the applied tree available for independent observation.
json_pair() {
    local outcome=$1 instance=$2 original=$directory mode file
    shift 2
    state > "$fixture/before"
    for mode in preview publish; do
        directory="$fixture/$name-$mode"
        cp -a "$original" "$directory"
        state > "$fixture/pair.state"
        cmp "$fixture/before" "$fixture/pair.state" || fail 'different starting state'
        local args=(--dry-run)
        if [[ $mode == publish ]]; then args=(--store-key "$fixture/key"); fi
        if edit "${args[@]}"; then
            [[ $outcome == accept ]] || fail 'claims did not block publication'
            file="$fixture/out"
            grep -q "mode=$([[ $mode == preview ]] && echo dry-run || echo apply)$" "$file" || fail 'wrong mode'
        else
            [[ $outcome == refuse && ! -s "$fixture/out" ]] || fail 'unexpected refusal'
            file="$fixture/error"
            grep -Fq 'E_EDIT_CLAIM' "$file" || fail 'wrong refusal'
        fi
        claims "$file" "$@" || fail 'wrong claim rows'
        json_rows "$file" "$instance" > "$fixture/decoded" || fail 'invalid claim JSON'
        cmp "$fixture/expected" "$fixture/decoded" || fail 'wrong JSON decisions'
        advice "$file" "$@" || fail 'wrong advice'
        state > "$fixture/after"
        if [[ $mode == preview || $outcome == refuse ]]; then
            cmp "$fixture/before" "$fixture/after" || fail 'source or writer state changed'
        else
            ! cmp -s "$fixture/before" "$fixture/after" || fail 'no change published'
        fi
        cases=$((cases + 1))
        printf 'ok change %s %s %s\n' "$name" "$mode" "$outcome"
    done
    directory=$original
}

asks='asks=allowed-before=>allowed-now,promised-before=>promised-now'
proven() {
    printf 'claim "%s" keeps=contracts verdict=PROVEN level=checked-ir instances=1\n' "$1"
    printf 'claim "%s" keeps=authority verdict=PROVEN level=checked-ir instances=1\n' "$1"
    printf 'claim "%s" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1\n' "$1"
}

# 1. The lost update. `let best` in the loop writes a new local
# that nothing reads: the returned `best` keeps one writer of two, and the
# line no longer reaches the result at all. The writers row says so and is
# advice: the change is not refused for it.
project p1 library <<'SOURCE'
struct Report { lines: Vec<String> }

fn record(mut report: Report, line: &str) -> Report {
    report.lines.push(line.to_string());
    report
}

fn longest(report: &Report) -> usize {
    let mut best = 0usize;
    for line in &report.lines {
        if line.len() > best { best = line.len(); }
    }
    best
}

pub fn main(mut world: World) {
    let mut out = world.stdout();
    let report = Report { lines: Vec::new() };
    let report = record(report, "parsed 3 modules");
    let report = record(report, "checked 41 functions");
    let count = report.lines.len();
    let width = longest(&report);
    out.write(format!("{count} lines, widest {width}\n").as_bytes());
}
SOURCE
shadow() {
    printf 'change "shadow best in the loop"\n%s' "$1"
    cat <<'CHANGE'
replace body longest {
    let mut best = 0usize;
    for line in &report.lines {
        if line.len() > best { let best = line.len(); }
    }
    best
}
CHANGE
}
mapfile -t kept < <(proven value@longest)
lost='verdict=REFUTED level=checked-ir instance="ir:longest" lost-update="best" parent-writers=9:1,11:32 candidate-writers=9:1 new-binding-never-read=11:9 lost-update="line" parent-writers=10:5 candidate-writers=none'
change p1-shadow < <(shadow '')
accept "${kept[@]}" \
    "claim \"value@longest\" advises=writers $lost"
# The account comes before the claims: the one function the change touched, found where it stood.
account 'account level=source-claim paired=1 not-matched=0 excluded=0' \
    'account "value@longest" paired="value@longest" place=same'
change p1-shadow-given-up < <(shadow $'changes writers of longest\n')
accept "${kept[@]}" "claim \"value@longest\" gives-up=writers $lost"
change p1-ties <<'CHANGE'
change "widest line counts ties"
replace body longest {
    let mut best = 0usize;
    for line in &report.lines {
        if line.len() >= best { best = line.len(); }
    }
    best
}
CHANGE
accept "${kept[@]}" 'claim "value@longest" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'
change p1-length-once <<'CHANGE'
change "take the length once"
replace body longest {
    let mut best = 0usize;
    for line in &report.lines {
        let n = line.len();
        if n > best { best = n; }
    }
    best
}
CHANGE
accept "${kept[@]}" 'claim "value@longest" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'
# The same fault as a JSON request claims nothing and is accepted as before.
request p1-json <<'JSON'
{"version":1,"operations":[{"op":"replace-body","id":"longest","source":"{\n    let mut best = 0usize;\n    for line in &report.lines {\n        if line.len() > best { let best = line.len(); }\n    }\n    best\n}"}]}
JSON
accept
request p1-claims < <(sed 's/"operations"/"claims":{},"operations"/' "$fixture/p1-json.json")
json_pair accept ir:longest "${kept[@]}" "claim \"value@longest\" advises=writers $lost"
for engine in interpreter native; do
    for side in preview publish; do
        width=20
        if [[ $side == publish ]]; then width=0; fi
        actual=$("$compiler" run main.vva --source-dir "$fixture/p1-claims-$side" "${libraries[@]}" --no-store --engine "$engine")
        [[ $actual == "2 lines, widest $width" ]] || fail "unexpected $engine result $actual"
    done
done

# Applied, the written fault is published, with its row and the advice line.
change p1-shadow-applied < <(shadow '')
apply
claims "$fixture/out" "${kept[@]}" "claim \"value@longest\" advises=writers $lost" || fail 'unexpected claim rows'
advice "$fixture/out" "claim \"value@longest\" advises=writers $lost" || fail 'unexpected advice line'
grep -Fq 'if line.len() > best { let best = line.len(); }' "$fixture/p1/main.vva" || fail 'the change was not published'

# 2. The lost input. A stronger precondition refuses callers
# that were served before; (1, 1) is such a call.
cp -r examples/schedule_units "$fixture/p2"
open "$fixture/p2" whole.vva library
capacity() {
    printf 'change "%s"\n%s' "$1" "$3"
    cat <<CHANGE
replace item planner::effort_days {
#[authority()]
#[requires($2)]
#[requires(effort >= 1usize)]
#[ensures(result >= 1usize)]
pub fn effort_days(effort: usize, capacity: usize) -> usize {
    (effort - 1usize) / capacity + 1usize
}
}
CHANGE
}
days=value@planner::effort_days
changed='verdict=REFUTED level=checked-ir instance="ir:planner::effort_days" changed=requires'
rest=(
    "claim \"$days\" keeps=authority verdict=PROVEN level=checked-ir instances=1"
    "claim \"$days\" keeps=callers ${changed/checked-ir/checked-ir $asks} lost-input=\"effort=1 capacity=1\""
    "claim \"$days\" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0"
)
change p2-contracts-given-up < <(capacity 'capacity of two' 'capacity >= 2usize' $'changes contracts of planner::effort_days\n')
refuse E_EDIT_CLAIM 'no source was published' "claim \"$days\" gives-up=contracts $changed" "${rest[@]}" \
    -- "changes callers of $days"
change p2-nothing-given-up < <(capacity 'capacity of two' 'capacity >= 2usize' '')
refuse E_EDIT_CLAIM 'no source was published' "claim \"$days\" keeps=contracts $changed" "${rest[@]}" \
    -- "changes contracts of $days" "changes callers of $days"
change p2-both-given-up < <(capacity 'capacity of two' 'capacity >= 2usize' "changes contracts of $days"$'\n'"changes callers of \"$days\""$'\n')
accept "claim \"$days\" gives-up=contracts $changed" "${rest[0]}" \
    "claim \"$days\" gives-up=callers ${changed/checked-ir/checked-ir $asks} lost-input=\"effort=1 capacity=1\"" "${rest[2]}"
change p2-same-inputs < <(capacity 'capacity is positive' 'capacity > 0usize' $'changes contracts of planner::effort_days\n')
accept "claim \"$days\" gives-up=contracts $changed" "${rest[0]}" \
    "claim \"$days\" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1" "${rest[2]}"
request p2-json <<'JSON'
{"version":1,"operations":[{"op":"replace-item","id":"planner::effort_days","source":"#[authority()]\n#[requires(capacity >= 2usize)]\n#[requires(effort >= 1usize)]\n#[ensures(result >= 1usize)]\npub fn effort_days(effort: usize, capacity: usize) -> usize {\n    (effort - 1usize) / capacity + 1usize\n}"}]}
JSON
accept

# Waiving graph identity alone keeps caller compatibility compulsory.
waiver='"claims":{"waive":[{"claim":"contracts","id":"planner::effort_days"}]}'
request p2-stricter < <(sed "s/\"operations\"/$waiver,\"operations\"/" "$fixture/p2-json.json")
json_pair refuse ir:planner::effort_days "claim \"$days\" gives-up=contracts $changed" "${rest[@]}"
request p2-equivalent < <(sed 's/capacity >= 2usize/capacity > 0usize/' "$fixture/p2-stricter.json")
json_pair accept ir:planner::effort_days "claim \"$days\" gives-up=contracts $changed" "${rest[0]}" \
    "claim \"$days\" keeps=callers verdict=PROVEN level=checked-ir $asks instances=1" "${rest[2]}"
grep -Fq '#[requires(capacity > 0usize)]' "$fixture/p2-equivalent-publish/planner.vva" || fail 'wrong guard published'
# Explicit requirements are independent and still run first.
request p2-require < <(sed 's/"operations"/"require":[{"id":"planner::effort_days","predicate":"contracts-unchanged"}],"operations"/' "$fixture/p2-equivalent.json")
refuse E_EDIT_REQUIRE 'contracts-unchanged'

# 3. Which writes feed the result, over loops, exits and branches. Replacing
# each body by a constant loses every feeding write, so the rows list them.
# Some writes arrive only over one exit: a `continue` (route), a `break` (route),
# a labelled `break` past a write that would replace it (search).
# A value that only decides a branch does not feed (seen, flag). A call that
# borrows a local mutably is one more write of it (slots).
project shapes plain <<'SOURCE'
fn pick(values: &[usize; 4], limit: usize) -> usize {
    let mut total = 0usize;
    let mut seen = 0usize;
    let mut index = 0usize;
    while index < 4usize {
        let value = values[index];
        index = index + 1usize;
        if value > limit { continue; }
        if value == 0usize { break; }
        total = total + value;
        seen = seen + 1usize;
    }
    if seen == 0usize { return limit; }
    total
}
fn choose(flag: bool, left: usize, right: usize) -> usize {
    let picked = if flag { left } else { right };
    let mut answer = picked;
    if flag { answer = answer + 1usize; }
    answer
}
fn bump(slot: &mut usize) { *slot = *slot + 1usize; }
fn through(start: usize) -> usize {
    let mut slots = start;
    let step = 2usize;
    bump(&mut slots);
    slots + step
}
fn nested(rows: &[[usize; 2]; 2]) -> usize {
    let mut best = 0usize;
    let mut row = 0usize;
    while row < 2usize {
        let mut sum = 0usize;
        let mut cell = 0usize;
        loop {
            if cell == 2usize { break; }
            sum = sum + rows[row][cell];
            cell = cell + 1usize;
        }
        if sum > best { best = sum; }
        row = row + 1usize;
    }
    best
}
fn clamp(value: usize, top: usize) -> usize {
    let mut result = value;
    if value > top { result = top; }
    result
}
fn route(values: &[usize; 4], stop: usize) -> usize {
    let mut last = 0usize;
    let mut index = 0usize;
    let mut found = 0usize;
    while index < 4usize {
        let value = values[index];
        index = index + 1usize;
        if value == stop { found = index; break; }
        if value > stop { last = value; continue; }
    }
    last + found
}
fn search(rows: &[[usize; 2]; 2], want: usize) -> usize {
    let mut at = 0usize;
    let mut row = 0usize;
    'rows: while row < 2usize {
        let mut cell = 0usize;
        while cell < 2usize {
            if rows[row][cell] == want { at = row + 1usize; break 'rows; }
            cell = cell + 1usize;
        }
        at = 0usize;
        row = row + 1usize;
    }
    at
}
pub fn main() -> usize {
    let values = [3usize, 1usize, 4usize, 1usize];
    let rows = [[1usize, 2usize], [5usize, 0usize]];
    pick(&values, 10usize) + choose(true, 1usize, 2usize) + through(1usize) + nested(&rows)
        + clamp(9usize, 5usize) + route(&values, 4usize) + search(&rows, 5usize)
}
SOURCE
change shapes-constant <<'CHANGE'
change "every body a constant"
replace body pick { 0usize }
replace body choose { 0usize }
replace body through { 0usize }
replace body nested { 0usize }
replace body route { 0usize }
replace body search { 0usize }
CHANGE
mapfile -t choose < <(proven value@choose)
mapfile -t nested < <(proven value@nested)
mapfile -t pick < <(proven value@pick)
mapfile -t route < <(proven value@route)
mapfile -t search < <(proven value@search)
mapfile -t through < <(proven value@through)
accept \
    "${choose[@]}" 'claim "value@choose" advises=writers verdict=REFUTED level=checked-ir instance="ir:choose" lost-update="answer" parent-writers=18:1,19:15 candidate-writers=none lost-update="picked" parent-writers=17:1 candidate-writers=none' \
    "${nested[@]}" 'claim "value@nested" advises=writers verdict=REFUTED level=checked-ir instance="ir:nested" lost-update="best" parent-writers=30:1,40:25 candidate-writers=none lost-update="cell" parent-writers=34:1,38:13 candidate-writers=none lost-update="row" parent-writers=31:1,41:9 candidate-writers=none lost-update="sum" parent-writers=33:1,37:13 candidate-writers=none' \
    "${pick[@]}" 'claim "value@pick" advises=writers verdict=REFUTED level=checked-ir instance="ir:pick" lost-update="index" parent-writers=4:1,7:9 candidate-writers=none lost-update="total" parent-writers=2:1,10:9 candidate-writers=none lost-update="value" parent-writers=6:1 candidate-writers=none' \
    "${route[@]}" 'claim "value@route" advises=writers verdict=REFUTED level=checked-ir instance="ir:route" lost-update="found" parent-writers=53:1,57:28 candidate-writers=none lost-update="index" parent-writers=52:1,56:9 candidate-writers=none lost-update="last" parent-writers=51:1,58:27 candidate-writers=none lost-update="value" parent-writers=55:1 candidate-writers=none' \
    "${search[@]}" 'claim "value@search" advises=writers verdict=REFUTED level=checked-ir instance="ir:search" lost-update="at" parent-writers=63:1,68:42,71:9 candidate-writers=none lost-update="row" parent-writers=64:1,72:9 candidate-writers=none' \
    "${through[@]}" 'claim "value@through" advises=writers verdict=REFUTED level=checked-ir instance="ir:through" lost-update="slots" parent-writers=24:1,26:5 candidate-writers=none lost-update="step" parent-writers=25:1 candidate-writers=none'
# The lost update outside a loop: the write in the branch replaced the first one
# on one path only, and the new binding takes it away on that path.
change shapes-branch-shadowed <<'CHANGE'
change "clamp into a new binding"
replace body clamp {
    let mut result = value;
    if value > top { let result = top; }
    result
}
CHANGE
mapfile -t clamp < <(proven value@clamp)
accept "${clamp[@]}" \
    'claim "value@clamp" advises=writers verdict=REFUTED level=checked-ir instance="ir:clamp" lost-update="result" parent-writers=46:1,47:22 candidate-writers=46:1 new-binding-never-read=47:5'
change shapes-branch-kept <<'CHANGE'
change "compare from the other side"
replace body clamp {
    let mut result = value;
    if top < value { result = top; }
    result
}
CHANGE
accept "${clamp[@]}" 'claim "value@clamp" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1'
# A renamed local is a new name: the row is REFUTED though nothing is lost.
change shapes-renamed <<'CHANGE'
change "call the sum a sum"
replace body choose {
    let picked = if flag { left } else { right };
    let mut outcome = picked;
    if flag { outcome = outcome + 1usize; }
    outcome
}
CHANGE
accept "${choose[@]}" \
    'claim "value@choose" advises=writers verdict=REFUTED level=checked-ir instance="ir:choose" lost-update="answer" parent-writers=18:1,19:15 candidate-writers=none'
# The same count in another shape is PROVEN; the row does not compare the values written.
change shapes-reordered <<'CHANGE'
change "count before the exits"
replace body pick {
    let mut total = 0usize;
    let mut seen = 0usize;
    let mut index = 0usize;
    while index < 4usize {
        let value = values[index];
        index = index + 1usize;
        if value > limit || value == 0usize { continue; }
        seen = seen + 1usize;
        total = total + value;
    }
    if seen == 0usize { return limit; }
    total
}
CHANGE
accept "${pick[@]}" 'claim "value@pick" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3'
# A write through a mutable borrow counts as the assignment it replaces, and
# taking it away is a lost update like any other.
change shapes-borrowed <<'CHANGE'
change "bump the answer"
replace body choose {
    let picked = if flag { left } else { right };
    let mut answer = picked;
    if flag { bump(&mut answer); }
    answer
}
CHANGE
accept "${choose[@]}" 'claim "value@choose" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'
change shapes-borrow-kept <<'CHANGE'
change "another step"
replace body through {
    let mut slots = start;
    let step = 3usize;
    bump(&mut slots);
    slots + step
}
CHANGE
accept "${through[@]}" 'claim "value@through" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'
change shapes-borrow-dropped <<'CHANGE'
change "no bump"
replace body through {
    let mut slots = start;
    let step = 2usize;
    slots + step
}
CHANGE
accept "${through[@]}" \
    'claim "value@through" advises=writers verdict=REFUTED level=checked-ir instance="ir:through" lost-update="slots" parent-writers=24:1,26:5 candidate-writers=24:1'

# What the flow follows beyond named locals: a temporary that a method borrows
# mutably (once), the iterator of a loop (widest), a write through a reference
# parameter that is read back (store) or that only the caller reads (fill),
# and the body of a closure (tally). Each cut is REFUTED, each reshaping PROVEN.
# A closure binds its argument to `v` where it is written, so `v` has a writer,
# and the cut leaves that writer deciding a branch only.
project reach library <<'SOURCE'
struct Counter { n: usize }
impl Counter {
    fn take(&mut self) -> usize { self.n }
}
struct Slot { n: usize }
fn once(a: usize, b: usize) -> usize {
    let x = a + b;
    Counter { n: x }.take()
}
fn widest(a: usize) -> usize {
    let floor = a + 1usize;
    let widths = [floor, 7usize, 9usize];
    let mut best = 0usize;
    for width in widths.iter() {
        if *width > best { best = *width; }
    }
    best
}
fn store(slot: &mut Slot, a: usize) -> usize {
    let y = a + 1usize;
    slot.n = y;
    slot.n
}
fn fill(out: &mut Vec<usize>, a: usize) {
    let y = a + 2usize;
    out.push(y);
}
fn tally(a: usize, b: usize) -> usize {
    let pick = |v: usize| -> usize {
        let mut best = 0usize;
        if v > best { best = v; }
        best
    };
    pick(a) + b
}
pub fn main() -> usize {
    let mut slot = Slot { n: 0usize };
    let mut out: Vec<usize> = Vec::new();
    fill(&mut out, 1usize);
    once(1usize, 2usize) + widest(3usize) + store(&mut slot, 4usize) + out[0usize] + tally(3usize, 4usize)
}
SOURCE
change reach-cut <<'CHANGE'
change "drop what flowed"
replace body once {
    let x = a + b;
    Counter { n: a }.take()
}
replace body widest {
    let floor = a + 1usize;
    let widths = [0usize, 7usize, 9usize];
    let mut best = 0usize;
    for width in widths.iter() {
        if *width > best { best = *width; }
    }
    best
}
replace body store {
    let y = a + 1usize;
    slot.n = a;
    slot.n
}
replace body fill {
    let y = a + 2usize;
    out.push(a);
}
replace body tally {
    let pick = |v: usize| -> usize {
        let mut best = 0usize;
        if v > best { let best = v; }
        best
    };
    pick(a) + b
}
CHANGE
mapfile -t fill < <(proven value@fill)
mapfile -t once < <(proven value@once)
mapfile -t store < <(proven value@store)
mapfile -t tally < <(proven value@tally)
mapfile -t widest < <(proven value@widest)
accept \
    "${fill[@]}" 'claim "value@fill" advises=writers verdict=REFUTED level=checked-ir instance="ir:fill" lost-update="y" parent-writers=25:1 candidate-writers=none new-binding-never-read=25:1' \
    "${once[@]}" 'claim "value@once" advises=writers verdict=REFUTED level=checked-ir instance="ir:once" lost-update="x" parent-writers=7:1 candidate-writers=none new-binding-never-read=7:1' \
    "${store[@]}" 'claim "value@store" advises=writers verdict=REFUTED level=checked-ir instance="ir:store" lost-update="y" parent-writers=20:1 candidate-writers=none new-binding-never-read=20:1' \
    "${tally[@]}" 'claim "value@tally" advises=writers verdict=REFUTED level=checked-ir instance="ir:tally" lost-update="best" parent-writers=30:1,31:23 candidate-writers=30:1 new-binding-never-read=31:9 lost-update="v" parent-writers=29:16 candidate-writers=none' \
    "${widest[@]}" 'claim "value@widest" advises=writers verdict=REFUTED level=checked-ir instance="ir:widest" lost-update="floor" parent-writers=11:1 candidate-writers=none new-binding-never-read=11:1'
change reach-kept <<'CHANGE'
change "the same flows, written the other way round"
replace body once {
    let x = b + a;
    Counter { n: x }.take()
}
replace body widest {
    let floor = 1usize + a;
    let widths = [7usize, floor, 9usize];
    let mut best = 0usize;
    for width in widths.iter() {
        if best < *width { best = *width; }
    }
    best
}
replace body store {
    let y = 1usize + a;
    slot.n = y;
    slot.n
}
replace body fill {
    let y = 2usize + a;
    out.push(y);
}
replace body tally {
    let pick = |v: usize| -> usize {
        let mut best = 0usize;
        if best < v { best = v; }
        best
    };
    pick(a) + b
}
CHANGE
accept "${fill[@]}" 'claim "value@fill" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${once[@]}" 'claim "value@once" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${store[@]}" 'claim "value@store" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${tally[@]}" 'claim "value@tally" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3' \
    "${widest[@]}" 'claim "value@widest" advises=writers verdict=PROVEN level=checked-ir instances=1 names=4'

# Writes that leave by another door: a destructor that stores what it was
# given (flushed), a reference that a call stored in another argument (linked),
# a captured local written in the body of the closure (bump), and a parameter
# that is assigned anew after the caller's storage was written through it
# (repoint, clear). Each cut takes one write away and is REFUTED; the same
# writes in another order are PROVEN. A cut body is one line shorter, so the
# candidate's writes stand one line higher for every cut above them.
project keep library <<'SOURCE'
use std::cell::Cell;
struct Flush<'a> { out: &'a mut usize, value: usize }
impl Drop for Flush<'_> {
    fn drop(&mut self) { *self.out = self.value; }
}
fn flushed(out: &mut usize, a: usize) {
    let mut total = a;
    total = total + 1usize;
    let flush = Flush { out, value: total };
}
fn linked(a: usize) -> usize {
    let cell = Cell::new(0usize);
    let mut cells: Vec<&Cell<usize>> = Vec::new();
    cells.push(&cell);
    let mut total = a;
    total = total + 1usize;
    cells[0usize].set(total);
    cell.get()
}
fn bump(a: usize) -> usize {
    let mut n = a;
    let mut step = |d: usize| { n = n + d; n = n * d; };
    step(3usize);
    n
}
fn repoint(mut out: &mut usize, a: usize) {
    let mut total = a;
    total = total + 1usize;
    *out = total;
    let mut scratch = 0usize;
    out = &mut scratch;
    *out = 7usize;
}
fn clear(mut slot: Option<&mut usize>, a: usize) {
    let mut total = a;
    total = total + 1usize;
    if let Some(inner) = &mut slot { **inner = total; }
    slot = None;
}
pub fn main() -> usize {
    let mut first = 0usize;
    let mut second = 0usize;
    let mut third = 0usize;
    flushed(&mut first, 1usize);
    repoint(&mut second, 1usize);
    clear(Some(&mut third), 1usize);
    first + second + third + linked(1usize) + bump(1usize)
}
SOURCE
change keep-cut <<'CHANGE'
change "one write less behind each door"
replace body flushed {
    let mut total = a;
    let flush = Flush { out, value: total };
}
replace body linked {
    let cell = Cell::new(0usize);
    let mut cells: Vec<&Cell<usize>> = Vec::new();
    cells.push(&cell);
    let mut total = a;
    cells[0usize].set(total);
    cell.get()
}
replace body bump {
    let mut n = a;
    let mut step = |d: usize| { n = n + d; };
    step(3usize);
    n
}
replace body repoint {
    let mut total = a;
    *out = total;
    let mut scratch = 0usize;
    out = &mut scratch;
    *out = 7usize;
}
replace body clear {
    let mut total = a;
    if let Some(inner) = &mut slot { **inner = total; }
    slot = None;
}
CHANGE
mapfile -t bump < <(proven value@bump)
mapfile -t clear < <(proven value@clear)
mapfile -t flushed < <(proven value@flushed)
mapfile -t linked < <(proven value@linked)
mapfile -t repoint < <(proven value@repoint)
accept \
    "${bump[@]}" 'claim "value@bump" advises=writers verdict=REFUTED level=checked-ir instance="ir:bump" lost-update="n" parent-writers=22:33,22:44 candidate-writers=20:33' \
    "${clear[@]}" 'claim "value@clear" advises=writers verdict=REFUTED level=checked-ir instance="ir:clear" lost-update="total" parent-writers=35:1,36:5 candidate-writers=32:1' \
    "${flushed[@]}" 'claim "value@flushed" advises=writers verdict=REFUTED level=checked-ir instance="ir:flushed" lost-update="total" parent-writers=7:1,8:5 candidate-writers=7:1' \
    "${linked[@]}" 'claim "value@linked" advises=writers verdict=REFUTED level=checked-ir instance="ir:linked" lost-update="total" parent-writers=15:1,16:5 candidate-writers=14:1' \
    "${repoint[@]}" 'claim "value@repoint" advises=writers verdict=REFUTED level=checked-ir instance="ir:repoint" lost-update="total" parent-writers=27:1,28:5 candidate-writers=25:1'
change keep-kept <<'CHANGE'
change "the same writes, each sum turned round"
replace body flushed {
    let mut total = a;
    total = 1usize + total;
    let flush = Flush { out, value: total };
}
replace body linked {
    let cell = Cell::new(0usize);
    let mut cells: Vec<&Cell<usize>> = Vec::new();
    cells.push(&cell);
    let mut total = a;
    total = 1usize + total;
    cells[0usize].set(total);
    cell.get()
}
replace body bump {
    let mut n = a;
    let mut step = |d: usize| { n = d + n; n = d * n; };
    step(3usize);
    n
}
replace body repoint {
    let mut total = a;
    total = 1usize + total;
    *out = total;
    let mut scratch = 0usize;
    out = &mut scratch;
    *out = 7usize;
}
replace body clear {
    let mut total = a;
    total = 1usize + total;
    if let Some(inner) = &mut slot { **inner = total; }
    slot = None;
}
CHANGE
accept "${bump[@]}" 'claim "value@bump" advises=writers verdict=PROVEN level=checked-ir instances=1 names=4' \
    "${clear[@]}" 'claim "value@clear" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3' \
    "${flushed[@]}" 'claim "value@flushed" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2' \
    "${linked[@]}" 'claim "value@linked" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3' \
    "${repoint[@]}" 'claim "value@repoint" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3'

# What a local shares with others: a struct that keeps a host handle beside a
# field of its own is still written when the field is (count), a write through
# a reference is seen by a read through the same reference (back), and an
# erased value may be the host handle, so what it is passed is handed on at
# the call even when the function never returns (fail).
project aliases library <<'SOURCE'
struct Log<'a> { out: &'a mut Stdout, n: u8 }
trait Sink { #[authority(stdout_write)] fn put(&mut self, b: u8); }
struct Line { out: Stdout }
impl Sink for Line { #[authority(stdout_write)] fn put(&mut self, b: u8) { self.out.write(&[b, 10u8]); } }
fn count(out: &mut Stdout, a: u8) -> u8 {
    let mut log = Log { out, n: 0u8 };
    log.n = a;
    log.n = log.n + 1u8;
    log.n
}
fn back(a: usize) -> usize {
    let mut total = a;
    let r = &mut total;
    *r = *r + 1usize;
    *r = *r * 2usize;
    *r
}
fn fail(sink: &mut dyn Sink, a: u8) -> u8 {
    let mut code = a;
    code = code + 1u8;
    sink.put(code);
    panic!("stop")
}
pub fn main(mut out: Stdout) -> usize {
    let n = count(&mut out, 1u8);
    let mut line = Line { out };
    if n > 9u8 { fail(&mut line, n); }
    back(1usize)
}
SOURCE
change aliases-cut <<'CHANGE'
change "one write less through each"
replace body count {
    let mut log = Log { out, n: 0u8 };
    log.n = a;
    log.n
}
replace body back {
    let mut total = a;
    let r = &mut total;
    *r = *r + 1usize;
    *r
}
replace body fail {
    let mut code = a;
    sink.put(code);
    panic!("stop")
}
CHANGE
mapfile -t back < <(proven value@back)
mapfile -t count < <(proven value@count)
mapfile -t fail < <(proven value@fail)
accept \
    "${back[@]}" 'claim "value@back" advises=writers verdict=REFUTED level=checked-ir instance="ir:back" lost-update="total" parent-writers=12:1,14:5,15:5 candidate-writers=11:1,13:5' \
    "${count[@]}" 'claim "value@count" advises=writers verdict=REFUTED level=checked-ir instance="ir:count" lost-update="log" parent-writers=6:1,7:5,8:5 candidate-writers=6:1,7:5' \
    "${fail[@]}" 'claim "value@fail" advises=writers verdict=REFUTED level=checked-ir instance="ir:fail" lost-update="code" parent-writers=19:1,20:5 candidate-writers=17:1'
change aliases-kept <<'CHANGE'
change "the same writes, each sum turned round"
replace body count {
    let mut log = Log { out, n: 0u8 };
    log.n = a;
    log.n = 1u8 + log.n;
    log.n
}
replace body back {
    let mut total = a;
    let r = &mut total;
    *r = 1usize + *r;
    *r = 2usize * *r;
    *r
}
replace body fail {
    let mut code = a;
    code = 1u8 + code;
    sink.put(code);
    panic!("stop")
}
CHANGE
accept "${back[@]}" 'claim "value@back" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2' \
    "${count[@]}" 'claim "value@count" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${fail[@]}" 'claim "value@fail" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1'

# What a closure shares with the body that makes it, and what one instruction
# counts for. A closure that captured a local and a reference to it writes the
# local through the reference (alias). Two captures of one local, and two
# locals of one name that a borrow links, are still written once by one
# instruction (fields, shadowed): the cut takes a write away and adds a `let`
# that only borrows, and the count does not rise to cover it. The twin keeps
# every write beside the same `let`. Every call that is passed the Cell is a
# write of it, `get` included, each at its own place and the inner call first.
# In `shadowed` the two reads of the last line feed nothing in the parent; in
# the cut the borrow links both cells, so `keep.get()` there reaches `n.get()`.
project captured library <<'SOURCE'
use std::cell::Cell;
struct P { a: i32, b: i32 }
fn alias(x: i32) -> i32 {
    let c = Cell::new(x);
    let r = &c;
    let bump = |d: i32| { r.set(r.get() + d); r.set(r.get() * 2i32); c.get() };
    bump(3i32)
}
fn fields(x: i32) -> i32 {
    let mut p = P { a: x, b: 0i32 };
    let mut step = |d: i32| { p.a = p.a + d; p.a = p.a * 2i32; p.b = p.b + 1i32; };
    step(3i32);
    p.a + p.b
}
fn shadowed(x: i32) -> i32 {
    let n = Cell::new(x);
    let keep = &n;
    let n = Cell::new(0i32);
    keep.set(keep.get() + 3i32);
    keep.set(keep.get() * 2i32);
    n.set(5i32);
    keep.get() + n.get()
}
pub fn main() -> i32 { alias(1i32) + fields(1i32) + shadowed(1i32) }
SOURCE
change captured-cut <<'CHANGE'
change "one write less, and a borrow that links"
replace body alias {
    let c = Cell::new(x);
    let r = &c;
    let bump = |d: i32| { r.set(r.get() + d); c.get() };
    bump(3i32)
}
replace body fields {
    let mut p = P { a: x, b: 0i32 };
    let mut step = |d: i32| { p.a = p.a + d; p.b = p.b + 1i32; let both = (&mut p.a, &mut p.b); };
    step(3i32);
    p.a + p.b
}
replace body shadowed {
    let n = Cell::new(x);
    let keep = &n;
    let n = Cell::new(0i32);
    keep.set(keep.get() + 3i32);
    n.set(5i32);
    let pair = (keep, &n);
    keep.get() + n.get()
}
CHANGE
mapfile -t alias < <(proven value@alias)
mapfile -t fields < <(proven value@fields)
mapfile -t shadowed < <(proven value@shadowed)
accept \
    "${alias[@]}" 'claim "value@alias" advises=writers verdict=REFUTED level=checked-ir instance="ir:alias" lost-update="c" parent-writers=6:33,6:27,6:53,6:47,6:70 candidate-writers=6:33,6:27,6:47' \
    "${fields[@]}" 'claim "value@fields" advises=writers verdict=REFUTED level=checked-ir instance="ir:fields" lost-update="p" parent-writers=11:31,11:46,11:64 candidate-writers=11:31,11:46' \
    "${shadowed[@]}" 'claim "value@shadowed" advises=writers verdict=REFUTED level=checked-ir instance="ir:shadowed" lost-update="n" parent-writers=16:1,18:1,19:14,19:5,20:14,20:5,21:5 candidate-writers=16:1,18:1,19:14,19:5,20:5,22:5'
change captured-kept <<'CHANGE'
change "every write kept beside the borrow that links"
replace body alias {
    let c = Cell::new(x);
    let r = &c;
    let bump = |d: i32| { r.set(d + r.get()); r.set(2i32 * r.get()); c.get() };
    bump(3i32)
}
replace body fields {
    let mut p = P { a: x, b: 0i32 };
    let mut step = |d: i32| { p.a = d + p.a; p.a = 2i32 * p.a; p.b = 1i32 + p.b; let both = (&mut p.a, &mut p.b); };
    step(3i32);
    p.a + p.b
}
replace body shadowed {
    let n = Cell::new(x);
    let keep = &n;
    let n = Cell::new(0i32);
    keep.set(3i32 + keep.get());
    keep.set(2i32 * keep.get());
    n.set(5i32);
    let pair = (keep, &n);
    keep.get() + n.get()
}
CHANGE
accept "${alias[@]}" 'claim "value@alias" advises=writers verdict=PROVEN level=checked-ir instances=1 names=5' \
    "${fields[@]}" 'claim "value@fields" advises=writers verdict=PROVEN level=checked-ir instances=1 names=4' \
    "${shadowed[@]}" 'claim "value@shadowed" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'

# A loop that always overwrites still leaves the first write in the result
# when the loop runs no time at all: the path that skips the loop.
project overwritten library <<'SOURCE'
fn last(values: &Vec<usize>) -> usize {
    let mut seen = 0usize;
    for v in values { seen = *v; }
    seen
}
pub fn main() -> usize {
    let mut values: Vec<usize> = Vec::new();
    values.push(3usize);
    values.push(4usize);
    last(&values)
}
SOURCE
mapfile -t last < <(proven value@last)
change overwritten-shadowed <<'CHANGE'
change "bind what was seen"
replace body last {
    let mut seen = 0usize;
    for v in values { let seen = *v; }
    seen
}
CHANGE
accept \
    "${last[@]}" 'claim "value@last" advises=writers verdict=REFUTED level=checked-ir instance="ir:last" lost-update="seen" parent-writers=2:1,3:23 candidate-writers=2:1 new-binding-never-read=3:5 lost-update="v" parent-writers=3:5 candidate-writers=none'
change overwritten-kept <<'CHANGE'
change "name what was seen first"
replace body last {
    let mut seen = 0usize;
    for v in values { let w = *v; seen = w; }
    seen
}
CHANGE
accept "${last[@]}" 'claim "value@last" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'

# A function declared in a block is named by the count of blocks above it, and a
# function a macro generates has no text of its own. Both are still compared.
project inner plain <<'SOURCE'
fn first(a: usize) -> usize { a }
fn f(a: usize, b: usize) -> usize {
    fn g(v: usize) -> usize {
        let mut best = 0usize;
        if v > best { best = v; }
        best
    }
    g(a) + b
}
macro_rules! def { ($name:ident, $p:ident, $body:expr) => { fn $name($p: usize) -> usize { $body } } }
def!(made, a, { let x = a + 1usize; x });
pub fn main() -> usize { first(1usize) + f(3usize, 4usize) + made(3usize) }
SOURCE
shifted() {
    printf 'change "a helper in first, and another g"
'
    printf 'replace body first { fn h(v: usize) -> usize { v } h(a) }
'
    printf 'replace body "value@$block0::g" {\n        let mut best = 0usize;\n        %s\n        best\n    }\n' "$1"
}
mapfile -t first < <(proven value@first)
mapfile -t f < <(proven value@f)
mapfile -t g < <(proven 'value@$block0::g')
change inner-shifted < <(shifted 'if v > best { let best = v; }')
accept \
    "${g[@]}" 'claim "value@$block0::g" advises=writers verdict=REFUTED level=checked-ir instance="ir:$block0::g" lost-update="best" parent-writers=4:1,5:23 candidate-writers=4:1 new-binding-never-read=5:9' \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    "${first[@]}" 'claim "value@first" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'
change inner-shifted-kept < <(shifted 'if best < v { best = v; }')
accept "${g[@]}" 'claim "value@$block0::g" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    "${first[@]}" 'claim "value@first" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'
mapfile -t made < <(proven value@made)
change macro-cut <<'CHANGE'
change "made returns its argument"
replace item macro-invocation:0 { def!(made, a, { let x = a + 1usize; a }); }
CHANGE
accept \
    "${made[@]}" 'claim "value@made" advises=writers verdict=REFUTED level=checked-ir instance="ir:made" lost-update="x" parent-writers=11:15 candidate-writers=none new-binding-never-read=11:15'
change macro-kept <<'CHANGE'
change "made adds from the other side"
replace item macro-invocation:0 { def!(made, a, { let x = 1usize + a; x }); }
CHANGE
accept "${made[@]}" 'claim "value@made" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1'

# A block added above renumbers the implementation blocks, and with them the
# identity of every instance below. The instances of one item are still paired.
project blocks plain <<'SOURCE'
struct Held<'a> { value: &'a i64 }
impl<'a> Held<'a> {
    fn get(&self) -> i64 { *self.value }
}
pub fn main() -> i64 {
    let n = 1i64;
    let held = Held { value: &n };
    held.get()
}
SOURCE
change blocks-added-above <<'CHANGE'
change "another block above"
add to main.vva before "type@Held" {
    struct Zero { w: i64 }
    impl Zero { fn zero(&self) -> i64 { self.w - self.w } }
}
replace body "Held<'a>::get" { *self.value + 0i64 }
CHANGE
mapfile -t held < <(proven "Held<'a>::get")
accept "${held[@]}" "claim \"Held<'a>::get\" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0"

# Two blocks of one function each declare `helper`, so the item and the name
# do not single one out, and the block ordinal is no guide: a block added above
# with a `helper` of its own takes the first ordinal. The helpers are paired by
# their order among the functions of that name in `f`, and only where the text
# agrees: the name of the paired helper must stand where the name stood. Three
# helpers for two pair none. A block above that declares another name leaves
# both helpers untouched, and only `f` is compared.
project helpers plain <<'SOURCE'
fn f(x: i32) -> i32 {
    let a = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; t = t * 2i32; t } helper(x) };
    let b = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 5i32; t } helper(x) };
    a * 100i32 + b
}
pub fn main() -> i32 { f(1i32) }
SOURCE
mapfile -t f < <(proven value@f)
unpaired() {
    printf 'claim "value@$block0::helper" %s verdict=UNDECIDED level=checked-ir%s reason=inner-function-not-paired\n' \
        keeps=contracts '' keeps=authority '' keeps=callers " $asks" advises=writers ''
}
mapfile -t helper < <(unpaired)
# every CLAIM...: the line that gives up each kept claim of both helpers.
every() { printf 'changes %s of value@$block0::helper\n' "$@"; printf 'changes %s of value@$block1::helper\n' "$@"; }
mapfile -t lines < <(every contracts authority callers)
change helpers-added-above <<'CHANGE'
change "a third helper above, the first one a write shorter"
replace body f {
    let z = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 0i32; t = t + 0i32; t } helper(0i32) };
    let a = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; t } helper(x) };
    let b = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 5i32; t } helper(x) };
    a * 100i32 + b + z
}
CHANGE
refuse E_EDIT_CLAIM 'no source was published' "${helper[@]}" "${helper[@]//block0/block1}" \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2' \
    -- "${lines[@]}"
# The line of `b` is as it was, so its helper is found in the third block. The
# line of `a` shares more words with the new first line than with its own.
account 'account level=source-claim paired=1 not-matched=2 excluded=0' \
    'account "value@$block0::helper" not-matched reason=count-changed place="value@$block0::helper"' \
    'account "value@$block1::helper" not-matched reason=count-changed place="value@$block2::helper"' \
    'account "value@f" paired="value@f" place=same'
change helpers-other-above <<'CHANGE'
change "another block above, the helpers as they were"
replace body f {
    let z = { fn other(x: i32) -> i32 { x } other(0i32) };
    let a = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; t = t * 2i32; t } helper(x) };
    let b = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 5i32; t } helper(x) };
    a * 100i32 + b + z
}
CHANGE
accept "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'
account 'account level=source-claim paired=1 not-matched=0 excluded=1' \
    'account "value@f" paired="value@f" place=same' \
    'account "value@$block0::other" excluded reason=added'
# The two helpers change places. Each name stands where it stood, so the
# helpers are paired in their order: the first lost a write, the second gained one.
change helpers-swapped <<'CHANGE'
change "the helpers change places"
replace body f {
    let a = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 5i32; t } helper(x) };
    let b = { fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; t = t * 2i32; t } helper(x) };
    a * 100i32 + b
}
CHANGE
mapfile -t first < <(proven 'value@$block0::helper')
mapfile -t second < <(proven 'value@$block1::helper')
accept \
    "${first[@]}" 'claim "value@$block0::helper" advises=writers verdict=REFUTED level=checked-ir instance="ir:$block0::helper" lost-update="t" parent-writers=2:15,2:57,2:71 candidate-writers=2:15,2:57' \
    "${second[@]}" 'claim "value@$block1::helper" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'
account 'account level=source-claim paired=3 not-matched=0 excluded=0' \
    'account "value@$block0::helper" paired="value@$block0::helper" place=same' \
    'account "value@$block1::helper" paired="value@$block1::helper" place=same' \
    'account "value@f" paired="value@f" place=same'

# The second helper loses a write where it stands, the first block goes and a
# new one comes last. In order, the second helper would be compared with the
# new one, which has as many writes: every row was PROVEN. Its name did not
# move, so the pairing is not held, and the first helper, whose name is gone,
# is one of several. When the new helper is a copy of the old text, the order
# finds nothing altered at all, and the text still shows the helper touched.
# The cut alone is REFUTED with its evidence, and an edit in place that keeps
# the writes is PROVEN.
project placed plain <<'SOURCE'
fn f(x: i32) -> i32 {
    let a = {
        fn helper(x: i32) -> i32 { x + 1i32 }
        helper(x)
    };
    let b = {
        fn helper(x: i32) -> i32 {
            let mut t = x;
            t = t + 1i32;
            t = t * 2i32;
            t
        }
        let once = helper(x);
        once
    };
    a + b
}
pub fn main() -> i32 { f(3i32) }
SOURCE
# swapped FIRST SECOND: the first block gone, the doubling cut, and a last block whose helper has these two statements.
swapped() {
    printf 'change "one block for another, and a write less between them"\nreplace body f {\n    let a = x + 1i32;\n'
    printf '    let b = {\n        fn helper(x: i32) -> i32 {\n            let mut t = x;\n            t = t + 1i32;\n            t\n        }\n'
    printf '        let once = helper(x);\n        once\n    };\n    let c = {\n        fn helper(x: i32) -> i32 {\n            let mut t = x;\n'
    printf '            %s\n            %s\n            t\n        }\n        0i32\n    };\n    a + b + c\n}\n' "$1" "$2"
}
places=('account level=source-claim paired=1 not-matched=2 excluded=0'
    'account "value@$block0::helper" not-matched reason=no-place place=none rule="value@$block0::helper"'
    'account "value@$block1::helper" not-matched reason=place-differs place="value@$block0::helper" rule="value@$block1::helper"'
    'account "value@f" paired="value@f" place=same')
change placed-cut-beside-swap < <(swapped 't = t + 5i32;' 't = t * 7i32;')
refuse E_EDIT_CLAIM 'no source was published' "${helper[@]}" "${helper[@]//block0/block1}" \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3' \
    -- "${lines[@]}"
account "${places[@]}"
change placed-cut-beside-copy < <(swapped 't = t + 1i32;' 't = t * 2i32;')
refuse E_EDIT_CLAIM 'no source was published' "${helper[@]}" "${helper[@]//block0/block1}" \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3' \
    -- "${lines[@]}"
account "${places[@]}"
# placed STATEMENT: the body of `f` with one statement in place of the doubling.
placed() {
    printf 'change "%s"\nreplace body f {\n    let a = {\n        fn helper(x: i32) -> i32 { x + 1i32 }\n        helper(x)\n    };\n' "$1"
    printf '    let b = {\n        fn helper(x: i32) -> i32 {\n            let mut t = x;\n            t = t + 1i32;\n%s            t\n        }\n' "$2"
    printf '        let once = helper(x);\n        once\n    };\n    a + b\n}\n'
}
change placed-cut-only < <(placed 'a write less' '')
accept \
    "${second[@]}" 'claim "value@$block1::helper" advises=writers verdict=REFUTED level=checked-ir instance="ir:$block1::helper" lost-update="t" parent-writers=8:1,9:13,10:13 candidate-writers=8:1,9:13' \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3'
change placed-kept < <(placed 'three times' $'            t = t * 3i32;\n')
accept "${second[@]}" 'claim "value@$block1::helper" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=3'
account 'account level=source-claim paired=2 not-matched=0 excluded=0' \
    'account "value@$block1::helper" paired="value@$block1::helper" place=same' \
    'account "value@f" paired="value@f" place=same'

# A helper two functions deep loses a write, and a copy of its old text comes
# to stand under another function. The copy is no counterpart: an inner
# function is never paired by its text, nor with a function of another item.
project copied plain <<'SOURCE'
fn f(x: i32) -> i32 {
    fn mid(x: i32) -> i32 {
        fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; t = t * 2i32; t }
        helper(x)
    }
    mid(x)
}
fn g(x: i32) -> i32 {
    let y = x;
    y
}
pub fn main() -> i32 { f(3i32) + g(0i32) }
SOURCE
# copied STATEMENT: the change that gives `g` the old text, and `f` a helper with or without the doubling.
copied() {
    printf 'change "%s"\nreplace body f {\n    fn mid(x: i32) -> i32 {\n' "$1"
    printf '        fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; %st }\n        helper(x)\n    }\n    mid(x)\n}\n' "$2"
    cat <<'CHANGE'
replace body g {
    fn mid(x: i32) -> i32 {
        fn helper(x: i32) -> i32 { let mut t = x; t = t + 1i32; t = t * 2i32; t }
        helper(x)
    }
    let y = x;
    y
}
CHANGE
}
mapfile -t mid < <(proven 'value@$block0::mid')
mapfile -t g < <(proven value@g)
change copied-cut < <(copied 'a write less, the old text elsewhere' '')
accept \
    "${mid[@]}" 'claim "value@$block0::mid" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    "${second[@]}" 'claim "value@$block1::helper" advises=writers verdict=REFUTED level=checked-ir instance="ir:$block1::helper" lost-update="t" parent-writers=3:9,3:51,3:65 candidate-writers=3:9,3:51' \
    "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    "${g[@]}" 'claim "value@g" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1'
account 'account level=source-claim paired=4 not-matched=0 excluded=2' \
    'account "value@$block0::mid" paired="value@$block0::mid" place=same' \
    'account "value@$block1::helper" paired="value@$block1::helper" place=same' \
    'account "value@f" paired="value@f" place=same' \
    'account "value@g" paired="value@g" place=same' \
    'account "value@$block2::mid" excluded reason=added' \
    'account "value@$block3::helper" excluded reason=added'
change copied-kept < <(copied 'the same text elsewhere' 't = t * 2i32; ')
accept "${g[@]}" 'claim "value@g" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1'
account 'account level=source-claim paired=1 not-matched=0 excluded=2' \
    'account "value@g" paired="value@g" place=same' \
    'account "value@$block2::mid" excluded reason=added' \
    'account "value@$block3::helper" excluded reason=added'

# A write is a write of the local it goes through, not of every name that a
# borrow links with it. A `let` that only borrows `n` and `m` does not make the
# writes of `m` count for `n`: the write of `n` that went is missed. The last
# `n.get()` now feeds, because `m` is read after it and shares its storage.
project linked library <<'SOURCE'
use std::cell::Cell;
fn f(x: i32) -> i32 {
    let n = Cell::new(x);
    let m = Cell::new(0i32);
    n.set(n.get() + 3i32);
    n.set(n.get() * 2i32);
    m.set(m.get() + 1i32);
    m.set(m.get() + 1i32);
    n.get() + m.get()
}
pub fn main() -> i32 { f(1i32) }
SOURCE
# linked STATEMENT: the body of `f` with a `let` that borrows both cells.
linked() {
    printf 'change "%s"\nreplace body f {\n    let n = Cell::new(x);\n    let m = Cell::new(0i32);\n    let pair = (&n, &m);\n' "$1"
    printf '    n.set(n.get() + 3i32);\n%s    m.set(m.get() + 1i32);\n    m.set(m.get() + 1i32);\n    n.get() + m.get()\n}\n' "$2"
}
change linked-cut < <(linked 'borrow both, double no more' '')
accept "${f[@]}" \
    'claim "value@f" advises=writers verdict=REFUTED level=checked-ir instance="ir:f" lost-update="n" parent-writers=3:1,5:11,5:5,6:11,6:5 candidate-writers=3:1,6:11,6:5,9:5'
change linked-kept < <(linked 'borrow both' $'    n.set(n.get() * 2i32);\n')
accept "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=2'

# The same in the body of a closure: two captures are not one storage because
# one closure holds both. The doubling moves from `n` to `m`.
project moved library <<'SOURCE'
use std::cell::Cell;
fn f(x: i32) -> i32 {
    let n = Cell::new(x);
    let m = Cell::new(1i32);
    let step = |d: i32| { n.set(n.get() + d); n.set(n.get() * 2i32); m.set(m.get() + 1i32); };
    step(3i32);
    n.get() * 10i32 + m.get()
}
pub fn main() -> i32 { f(1i32) }
SOURCE
# moved STATEMENT: the body of `f` with one statement in place of the doubling of `n`.
moved() {
    printf 'change "%s"\nreplace body f {\n    let n = Cell::new(x);\n    let m = Cell::new(1i32);\n' "$1"
    printf '    let step = |d: i32| { n.set(n.get() + d); %s m.set(m.get() + 1i32); };\n    step(3i32);\n    n.get() * 10i32 + m.get()\n}\n' "$2"
}
change moved-cut < <(moved 'double the other cell' 'm.set(m.get() * 2i32);')
accept "${f[@]}" \
    'claim "value@f" advises=writers verdict=REFUTED level=checked-ir instance="ir:f" lost-update="n" parent-writers=5:33,5:27,5:53,5:47 candidate-writers=5:33,5:27'
change moved-kept < <(moved 'three times' 'n.set(n.get() * 3i32);')
accept "${f[@]}" 'claim "value@f" advises=writers verdict=PROVEN level=checked-ir instances=1 names=6'

# 4. Contracts and callers, in both directions, and a generic function nothing instantiates.
project promises plain <<'SOURCE'
#[requires(n >= 2)]
#[ensures(result >= 1)]
fn step(n: i64) -> i64 { n - 1i64 }
fn spare<T>(value: T) -> T { value }
pub fn main() -> i64 { step(4i64) }
SOURCE
promise() {
    printf 'change "%s"\n%s' "$1" "$4"
    printf 'replace item step {\n#[requires(%s)]\n#[ensures(%s)]\nfn step(n: i64) -> i64 { n - 1i64 }\n}\n' "$2" "$3"
}
step_rest=(
    'claim "value@step" keeps=authority verdict=PROVEN level=checked-ir instances=1'
    'claim "value@step" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1'
    'claim "value@step" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'
)
# More inputs and a stronger promise serve every old caller: only the contract text changed.
change promises-weaker-requires < <(promise 'serve one too' 'n >= 1' 'result >= 1' '')
refuse E_EDIT_CLAIM 'no source was published' \
    'claim "value@step" keeps=contracts verdict=REFUTED level=checked-ir instance="ir:step" changed=requires' "${step_rest[@]}" \
    -- 'changes contracts of value@step'
change promises-weaker-requires-given-up < <(promise 'serve one too' 'n >= 1' 'result >= 1' $'changes contracts of step\n')
accept 'claim "value@step" gives-up=contracts verdict=REFUTED level=checked-ir instance="ir:step" changed=requires' "${step_rest[@]}"
change promises-stronger-ensures < <(promise 'promise two' 'n >= 2' 'result >= 2' $'changes contracts of step\n')
accept 'claim "value@step" gives-up=contracts verdict=REFUTED level=checked-ir instance="ir:step" changed=ensures' "${step_rest[@]}"
# A weaker promise is a lost promise: a caller could rely on a result of at least one.
change promises-weaker-ensures < <(promise 'promise less' 'n >= 2' 'result >= 0' $'changes contracts of step\n')
refuse E_EDIT_CLAIM 'no source was published' \
    'claim "value@step" gives-up=contracts verdict=REFUTED level=checked-ir instance="ir:step" changed=ensures' "${step_rest[0]}" \
    'claim "value@step" keeps=callers verdict=REFUTED level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instance="ir:step" changed=ensures lost-promise="n=2 result=0"' "${step_rest[2]}" \
    -- 'changes callers of value@step'
# A weaker promise carries an independent result witness. Giving up the
# callers claim explicitly changes only its obligation and publication.
request promise-claims <<'JSON'
{"version":1,"claims":{"waive":[{"claim":"contracts","id":"step"}]},"operations":[{"op":"replace-item","id":"step","source":"#[requires(n >= 2)]\n#[ensures(result >= 0)]\nfn step(n: i64) -> i64 { n - 1i64 }"}]}
JSON
weaker='instance="ir:step" changed=ensures'
json_pair refuse ir:step "claim \"value@step\" gives-up=contracts verdict=REFUTED level=checked-ir $weaker" "${step_rest[0]}" \
    "claim \"value@step\" keeps=callers verdict=REFUTED level=checked-ir $asks $weaker lost-promise=\"n=2 result=0\"" "${step_rest[2]}"
request promise-waived < <(sed 's/"waive":\[/"waive":[{"claim":"callers","id":"step"},/' "$fixture/promise-claims.json")
json_pair accept ir:step "claim \"value@step\" gives-up=contracts verdict=REFUTED level=checked-ir $weaker" "${step_rest[0]}" \
    "claim \"value@step\" gives-up=callers verdict=REFUTED level=checked-ir $asks $weaker lost-promise=\"n=2 result=0\"" "${step_rest[2]}"

# A departure must name a function the change alters, once.
change promises-unaltered < <({ promise 'serve one too' 'n >= 1' 'result >= 1' $'changes contracts of step\n'; echo 'changes callers of main'; })
refuse E_EDIT_CHANGE 'names no function with a body whose text this change alters'
change promises-twice < <(promise 'serve one too' 'n >= 1' 'result >= 1' $'changes contracts of step\nchanges contracts of value@step\n')
refuse E_EDIT_CHANGE 'is written twice'
# Nothing instantiates `spare`, so no checked instance exists and nothing is decided.
change promises-uninstantiated <<'CHANGE'
change "name the spare"
replace body spare { let kept = value; kept }
CHANGE
undecided=()
for kind in contracts authority callers writers; do
    undecided+=("claim \"value@spare\" $([[ $kind == writers ]] && echo advises || echo keeps)=$kind verdict=UNDECIDED level=checked-ir$([[ $kind != callers ]] || echo " $asks") reason=no-checked-instance")
done
refuse E_EDIT_CLAIM 'no source was published' "${undecided[@]}" -- 'changes contracts of value@spare' \
    'changes authority of value@spare' 'changes callers of value@spare'
request spare-claims <<'JSON'
{"version":1,"claims":{},"operations":[{"op":"replace-body","id":"spare","source":"{ let kept = value; kept }"}]}
JSON
json_pair refuse '' "${undecided[@]}"
request spare-duplicate < <(sed 's/"claims":{}/"claims":{"waive":[{"claim":"callers","id":"spare"},{"claim":"callers","id":"value@spare"}]}/' "$fixture/spare-claims.json")
refuse E_EDIT_CHANGE 'is written twice'
request spare-unchanged < <(sed 's/"claims":{}/"claims":{"waive":[{"claim":"callers","id":"main"}]}/' "$fixture/spare-claims.json")
refuse E_EDIT_CHANGE 'names no function with a body whose text this change alters'
request spare-unknown < <(sed 's/"callers"/"caller"/' "$fixture/spare-unchanged.json")
refuse E_EDIT_REQUEST 'unknown claim caller'
request spare-invalid < <(sed 's/"claims":{}/"claims":false/' "$fixture/spare-claims.json")
refuse E_EDIT_REQUEST 'claims must be an object'
request spare-rename <<'JSON'
{"version":1,"claims":{},"operations":[{"op":"rename","id":"spare","name":"other"}]}
JSON
refuse E_EDIT_REQUEST 'claims require operations supported by --change'

# A changed signature leaves the callers claim undecided; the caller is altered in the same change.
change promises-signature <<'CHANGE'
change "a second argument"
changes callers of step
replace item step {
#[requires(n >= 2)]
#[ensures(result >= 1)]
fn step(n: i64, by: i64) -> i64 { n - by }
}
replace body main { step(4i64, 1i64) }
CHANGE
mapfile -t main_kept < <(proven value@main)
accept "${main_kept[@]}" 'claim "value@main" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    'claim "value@step" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@step" keeps=authority verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@step" gives-up=callers verdict=UNDECIDED level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now reason=signature-changed same-signature=VIOLATED instance="ir:step"' \
    'claim "value@step" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'

# A type the signature names gains a field. The signature is the same as
# written and no contract observes it, so the callers are kept.
project named plain <<'SOURCE'
struct Pile { n: usize }
impl Pile {
    fn count(&self) -> usize { self.n }
}
pub fn main() -> usize {
    let p = Pile { n: 3usize };
    p.count()
}
SOURCE
change named-field-added <<'CHANGE'
change "a spare field"
replace item "type@Pile" { struct Pile { n: usize, spare: usize } }
replace body Pile::count { self.n + self.spare }
replace body main {
    let p = Pile { n: 3usize, spare: 0usize };
    p.count()
}
CHANGE
accept 'claim "Pile::count" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    'claim "Pile::count" keeps=authority verdict=PROVEN level=checked-ir instances=1' \
    'claim "Pile::count" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1 signature=as-written' \
    'claim "Pile::count" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    'claim "value@main" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@main" keeps=authority verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@main" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1' \
    'claim "value@main" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1'
# The struct carries no claim, and the account says so.
account 'account level=source-claim paired=2 not-matched=0 excluded=1' \
    'account "Pile::count" paired="Pile::count" place=same' \
    'account "value@main" paired="value@main" place=same' \
    'account "type@Pile" excluded reason=no-claim kind=struct change=altered'

# 5. Authority: a new host operation is refused, and shown when given up.
project effects library <<'SOURCE'
fn report(out: &mut Stdout, value: i64) -> i64 { value + 1i64 }
pub fn main(mut out: Stdout) -> i64 { report(&mut out, 41i64) }
SOURCE
loud() {
    printf 'change "say so"\n%s' "$1"
    printf 'replace body report { let _ = out.write(b"changed\\n"); value + 1i64 }\n'
}
gained='verdict=REFUTED level=checked-ir instance="ir:report" gained="stdout_write"'
change effects-gained < <(loud '')
refuse E_EDIT_CLAIM 'no source was published' \
    'claim "value@report" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    "claim \"value@report\" keeps=authority $gained" \
    'claim "value@report" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1' \
    'claim "value@report" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    -- 'changes authority of value@report'
change effects-given-up < <(loud $'changes authority of report\n')
accept 'claim "value@report" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    "claim \"value@report\" gives-up=authority $gained" \
    'claim "value@report" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1' \
    'claim "value@report" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'

# A closure the function hands back is part of what the function may do.
project handed library <<'SOURCE'
fn make(value: i64) -> impl Fn(&mut Stdout) -> i64 { move |o: &mut Stdout| { value + 1i64 } }
pub fn main(mut out: Stdout) -> i64 { let g = make(41i64); g(&mut out) }
SOURCE
mapfile -t make < <(proven value@make)
change handed-gained <<'CHANGE'
change "the returned closure writes"
replace body make { move |o: &mut Stdout| { let _ = o.write(b"x\n"); value + 1i64 } }
CHANGE
refuse E_EDIT_CLAIM 'no source was published' \
    'claim "value@make" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@make" keeps=authority verdict=REFUTED level=checked-ir instance="ir:make" gained="stdout_write"' \
    'claim "value@make" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1' \
    'claim "value@make" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    -- 'changes authority of value@make'
change handed-kept <<'CHANGE'
change "the returned closure adds two"
replace body make { move |o: &mut Stdout| { value + 2i64 } }
CHANGE
accept "${make[@]}" 'claim "value@make" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'

# A value whose destructor writes, built and handed back, is something the
# function gives its caller to end. A destructor that reaches no host operation
# gains nothing.
project ended library <<'SOURCE'
struct Line<'a> { out: &'a mut Stdout, b: u8 }
impl Drop for Line<'_> { fn drop(&mut self) { self.out.write(&[self.b, 10u8]); } }
struct Quiet { b: u8 }
impl Drop for Quiet { fn drop(&mut self) { self.b = 0u8; } }
enum Slot<'a> { Full(Line<'a>), Still(Quiet), Empty }
fn arm<'a>(out: &'a mut Stdout, b: u8) -> Slot<'a> { let code = b; Slot::Empty }
pub fn main(mut world: World) { let mut out = world.stdout(); let g = arm(&mut out, 65u8); }
SOURCE
mapfile -t arm < <(proven value@arm)
# Empty gives a bound on the missing view. Full hands back exactly the
# input, so the checked origins change as well as the authority.
change ended-gained <<'CHANGE'
change "hand back a line that writes when it ends"
replace body arm { let code = b; Slot::Full(Line { out, b: code }) }
CHANGE
refuse E_EDIT_CLAIM 'no source was published' \
    "${arm[0]}" 'claim "value@arm" keeps=authority verdict=REFUTED level=checked-ir instance="ir:arm" gained="stdout_write"' \
    'claim "value@arm" keeps=callers verdict=UNDECIDED level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now reason=signature-changed same-return-origins=VIOLATED instance="ir:arm"' \
    'claim "value@arm" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    -- 'changes authority of value@arm' 'changes callers of value@arm'
change ended-kept <<'CHANGE'
change "hand back a value that ends quietly"
replace body arm { let code = b; Slot::Still(Quiet { b: code }) }
CHANGE
accept "${arm[@]}" 'claim "value@arm" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'

# The same value built behind a call through an erased value: the call may be
# a call of any function the program puts behind that trait, so what `make`
# builds is something `arm` hands back. A method that builds a quiet value
# gains nothing.
project built plain <<'SOURCE'
struct Line { out: Stdout, b: u8 }
impl Drop for Line { fn drop(&mut self) { self.out.write(&[self.b, 10u8]); } }
struct Quiet { b: u8 }
impl Drop for Quiet { fn drop(&mut self) { self.b = 0u8; } }
enum Slot { Full(Line), Still(Quiet), Empty }
trait Maker { fn make(&self, out: Stdout, b: u8) -> Slot; }
trait Calm { fn rest(&self, b: u8) -> Slot; }
struct Plain { k: u8 }
impl Maker for Plain { fn make(&self, out: Stdout, b: u8) -> Slot { Slot::Full(Line { out, b }) } }
impl Calm for Plain { fn rest(&self, b: u8) -> Slot { Slot::Still(Quiet { b }) } }
fn arm(maker: &dyn Maker, calm: &dyn Calm, out: Stdout, b: u8) -> Slot { let code = b; Slot::Empty }
pub fn main(mut world: World) { let plain = Plain { k: 0u8 }; let g = arm(&plain, &plain, world.stdout(), 65u8); }
SOURCE
change built-gained <<'CHANGE'
change "let the maker build the line"
replace body arm { let code = b; maker.make(out, code) }
CHANGE
refuse E_EDIT_CLAIM 'no source was published' \
    "${arm[0]}" 'claim "value@arm" keeps=authority verdict=REFUTED level=checked-ir instance="ir:arm" gained="stdout_write"' "${arm[2]}" \
    'claim "value@arm" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    -- 'changes authority of value@arm'
change built-kept <<'CHANGE'
change "let the calm one build a quiet value"
replace body arm { let code = b; calm.rest(code) }
CHANGE
accept "${arm[@]}" 'claim "value@arm" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'

# 6. The written form: every operation, source that holds braces in strings,
# characters and comments, and a module named by its file.
mkdir "$fixture/modules" "$fixture/modules/a" "$fixture/modules/b"
cat > "$fixture/modules/main.vva" <<'SOURCE'
mod util;
mod a;
mod b;
fn unused() -> i64 { 0i64 }
pub fn main() -> i64 {
    let first = util::one();
    first + a::two() + b::three()
}
SOURCE
printf 'pub fn one() -> i64 { 1i64 }\n' > "$fixture/modules/util.vva"
printf 'pub fn two() -> i64 { 2i64 }\n' > "$fixture/modules/a/mod.vva"
printf 'pub fn three() -> i64 { 3i64 }\n' > "$fixture/modules/b/mod.vva"
open "$fixture/modules" main.vva plain
change form-operations <<'CHANGE'
// Comments stand between operations.
change "every operation"
add to util.vva {
    pub fn four() -> i64 { 4i64 }
    /// A brace in a string "}" or a comment } closes nothing.
    pub fn brace() -> i64 {
        let _close = "}"; // }
        let open = '{'; /* } */
        if open == '{' { 5i64 } else { 0i64 }
    }
}
add to "type@a" before a::two { pub fn zero() -> i64 { 0i64 } }
insert in main after { let first = util::one(); } { let first = first + util::four() + util::brace(); }
replace item b::three { pub fn three() -> i64 { 3i64 + crate::a::zero() } }
remove unused
CHANGE
apply
claims "$fixture/out" 'claim "value@b::three" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@b::three" keeps=authority verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@b::three" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1' \
    'claim "value@b::three" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    'claim "value@main" keeps=contracts verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@main" keeps=authority verdict=PROVEN level=checked-ir instances=1' \
    'claim "value@main" keeps=callers verdict=PROVEN level=checked-ir asks=allowed-before=>allowed-now,promised-before=>promised-now instances=1' \
    'claim "value@main" advises=writers verdict=PROVEN level=checked-ir instances=1 names=1' || fail 'unexpected claim rows'
grep -Fxq 'change title="every operation" operations=5 departures=0' "$fixture/out" || fail 'missing change row'
# Added and removed functions carry no claim; each has its line.
account 'account level=source-claim paired=2 not-matched=0 excluded=4' \
    'account "value@b::three" paired="value@b::three" place=same' \
    'account "value@main" paired="value@main" place=same' \
    'account "value@unused" excluded reason=removed place=none' \
    'account "value@a::zero" excluded reason=added' \
    'account "value@util::brace" excluded reason=added' \
    'account "value@util::four" excluded reason=added'
grep -Fq 'pub fn four() -> i64 { 4i64 }' "$directory/util.vva" || fail 'first added item is missing'
grep -Fq 'pub fn brace() -> i64 {' "$directory/util.vva" || fail 'second added item is missing'
zero=$(grep -n 'pub fn zero() -> i64 { 0i64 }' "$directory/a/mod.vva" | cut -d: -f1)
two=$(grep -n 'pub fn two()' "$directory/a/mod.vva" | cut -d: -f1)
[[ -n $zero && -n $two && $zero -lt $two ]] || fail 'item was not added before its anchor'
! grep -q unused "$directory/main.vva" || fail 'item was not removed'
for engine in native interpreter; do
    [[ $("$compiler" run main.vva --source-dir "$directory" --no-library --no-store --engine "$engine") == 15 ]] \
        || fail "wrong $engine result"
done
# The same path and several items in a JSON request.
request form-json-path <<'JSON'
{"version":1,"operations":[{"op":"add-item","id":"a/mod.vva","source":"pub fn six() -> i64 { 6i64 }\npub fn seven() -> i64 { 7i64 }"},
 {"op":"add-item","id":"main.vva","source":"fn eight() -> i64 { 8i64 }"}]}
JSON
accept
grep -Fq '"type@a" level=source-claim operation-target' "$fixture/out" || fail 'path did not select its module'
grep -Fq '"crate" level=source-claim operation-target' "$fixture/out" || fail 'root path did not select the crate'
request form-json-no-item <<'JSON'
{"version":1,"operations":[{"op":"add-item","id":"util.vva","source":""}]}
JSON
refuse E_EDIT_ITEM 'add-item source must contain at least one item'
change form-two-files <<'CHANGE'
change "which mod.vva"
add to mod.vva { pub fn nine() -> i64 { 9i64 } }
CHANGE
refuse E_EDIT_AMBIGUOUS 'this path names several loaded module files'
change form-no-file <<'CHANGE'
change "no such file"
add to missing.vva { pub fn nine() -> i64 { 9i64 } }
CHANGE
refuse E_EDIT_IDENTITY 'no loaded module has this source file'
while IFS=';' read -r reason text; do
    printf '%b' "$text" > "$fixture/form-fault.change"
    name=form-fault form=(--change "$fixture/form-fault.change")
    refuse E_EDIT_CHANGE "$reason"
done <<'FAULTS'
line 1: expected `change`;replace body main { 1i64 }\n
line 2: expected `replace`, `add to`, `insert in`, `remove` or `changes`;change "t"\nrename main other\n
line 2: this `{` is never closed;change "t"\nreplace body main { 1i64\n
line 2: this `{` is never closed;change "t"\nreplace body main { "}\n
line 3: expected `{`;change "t"\nreplace body main\n
line 2: expected `replace body ID {...}` or `replace item ID {...}`;change "t"\nreplace call main { 1i64 }\n
line 3: expected `changes contracts|authority|callers|writers of ID`;change "t"\nreplace body main { 1i64 }\nchanges speed of main\n
line 3: the change has no operation;change "t"\nchanges callers of main\n
line 1: a title has no closing quote;change "t\n
FAULTS
form=(--change "$fixture/form-fault.change" --request "$fixture/form-json-path.json")
name=form-two-requests
refuse E_USAGE 'edit accepts one of --change, --request or --against'

# Escaped characters: a backslash, and a quote beside a brace.
project escapes plain <<'SOURCE'
fn kind(c: char) -> i64 { 0i64 }
fn other(c: char) -> i64 { 0i64 }
pub fn main() -> i64 { kind('a') + other('b') }
SOURCE
change form-escapes <<'CHANGE'
change "escaped characters"
replace body kind {
    if c == '\\' { 1i64 } else { 0i64 }
}
replace body other {
    match c { '\''|'}' => 1i64, _ => 0i64 }
}
CHANGE
mapfile -t kind < <(proven value@kind)
mapfile -t other < <(proven value@other)
accept "${kind[@]}" 'claim "value@kind" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    "${other[@]}" 'claim "value@other" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'

# 7. A library file. The two programs are compared as SOURCE demands them, and
# every library body of the candidate is admitted in a pass of its own. Where
# the comparison needs a function SOURCE never calls, both sides are elaborated
# with every library body, as before.
mkdir -p "$fixture/lib/library"
cat > "$fixture/lib/library/lib.vva" <<'SOURCE'
pub fn double(value: i64) -> i64 { value + value }
pub fn spare(value: i64) -> i64 { double(value) + 1i64 }
SOURCE
printf '%s\n' 'fn main() -> i64 { std::double(4i64) }' > "$fixture/lib/main.vva"
open "$fixture/lib" main.vva own
# validation TEXT: the report's last program field, to the end of its line.
validation() { grep -Eq "^program level=checked-ir .* library-validation=$1\$" "$fixture/out" || fail "expected library-validation=$1"; }
mapfile -t double < <(proven value@std::double)
mapfile -t spare < <(proven value@std::spare)
request library-called <<'JSON'
{"version":1,"operations":[{"op":"replace-body","id":"std::double","source":"{ value * 2i64 }"}]}
JSON
accept
validation 'all library-comparison=demanded'
# `spare` is never called, and the candidate's library pass still refuses it.
request library-uncalled-body-breaks <<'JSON'
{"version":1,"operations":[{"op":"replace-item","id":"std::double","source":"pub fn double(value: i64, times: i64) -> i64 { value * times }"},
 {"op":"replace-body","id":"main","source":"{ std::double(4i64, 2i64) }"}]}
JSON
refuse E_EDIT_CHECK 'lib.vva:2:'
request library-uncalled-body-follows <<'JSON'
{"version":1,"operations":[{"op":"replace-item","id":"std::double","source":"pub fn double(value: i64, times: i64) -> i64 { value * times }"},
 {"op":"replace-body","id":"main","source":"{ std::double(4i64, 2i64) }"},
 {"op":"replace-body","id":"std::spare","source":"{ double(value, 2i64) + 1i64 }"}]}
JSON
accept
validation all
change library-claims-called <<'CHANGE'
change "double by multiplying"
replace body std::double { value * 2i64 }
CHANGE
accept "${double[@]}" 'claim "value@std::double" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'
validation 'all library-comparison=demanded'
# A claim about a function SOURCE never calls is decided with every library body.
change library-claims-uncalled <<'CHANGE'
change "one more"
replace body std::spare { double(value) + 2i64 }
CHANGE
accept "${spare[@]}" 'claim "value@std::spare" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'
validation all
change library-claims-uncalled-refused <<'CHANGE'
change "spare wants a positive value"
replace item std::spare {
#[requires(value >= 1)]
pub fn spare(value: i64) -> i64 { double(value) + 1i64 }
}
CHANGE
narrowed='verdict=REFUTED level=checked-ir instance="ir:std::spare" changed=requires'
refuse E_EDIT_CLAIM 'no source was published' "claim \"value@std::spare\" keeps=contracts $narrowed" "${spare[1]}" \
    "claim \"value@std::spare\" keeps=callers ${narrowed/checked-ir/checked-ir $asks} lost-input=\"value=0\"" \
    'claim "value@std::spare" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    -- 'changes contracts of value@std::spare' 'changes callers of value@std::spare'
# The change itself takes away the only call: the comparison starts again whole.
change library-claims-call-removed <<'CHANGE'
change "stop calling double"
replace body main { 8i64 }
replace body std::double { value * 2i64 }
CHANGE
mapfile -t main_lib < <(proven value@main)
accept "${main_lib[@]}" 'claim "value@main" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0' \
    "${double[@]}" 'claim "value@std::double" advises=writers verdict=PROVEN level=checked-ir instances=1 names=0'
validation all
request library-require <<'JSON'
{"version":1,"operations":[{"op":"replace-body","id":"std::double","source":"{ value * 2i64 }"}],
 "require":[{"predicate":"contracts-unchanged","id":"std::double"}]}
JSON
accept
validation all
printf 'ok change cases=%s; expected=106 %s\n' "$cases" "$([[ $cases == 106 ]] && echo complete || echo partial)"
[[ $cases == 106 ]]
