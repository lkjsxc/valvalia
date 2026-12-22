#!/usr/bin/env bash
# The local certificate alone cannot distinguish an untouched caller from an
# unrelated function. Check the observed answer as well as the partition.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
mkdir -p target
work=$(mktemp -d "$PWD/target/change-note.XXXXXX")
trap 'status=$?; if ((status)); then echo "change note fixture: $work" >&2; else rm -rf "$work"; fi' EXIT
note() {
    "$compiler" certificate "$work/new.vva" --against "$work/old.vva" --no-store "$@"
}
check_note() {
    note "$@" --format note-json --limit 10000 > "$work/note.json"
    jq -e '
        [.impact.affected, .impact.unknown, .impact.unaffected] as $classes |
        all($classes[]; .omitted==0 and .count==(.instances|length)) and
        ([$classes[].instances[]] | length) == .counts.candidate_instances and
        ([$classes[].instances[]] | unique | length) == .counts.candidate_instances and
        .counts.omitted==0' "$work/note.json" >/dev/null
}
# Keep this four-function graph independent of the concrete methods that
# library contracts add to every checked root.
cat >"$work/old.vva" <<'SOURCE'
fn accepts(byte: u8) -> bool { byte != 47u8 }
fn header() -> bool { accepts(47u8) }
pub fn probe() -> bool { header() }
fn unrelated() -> bool { true }
SOURCE
sed 's/47u8 }/48u8 }/' "$work/old.vva" > "$work/new.vva"
for engine in native interpreter; do
    [[ $("$compiler" run "$work/old.vva" --engine "$engine" --no-store --no-library) == false ]]
    [[ $("$compiler" run "$work/new.vva" --engine "$engine" --no-store --no-library) == true ]]
done
check_note --no-library
# Removing the pending.push(*caller) loop from impact::propagate must fail here.
jq -e '([.changes[] | select(.kind=="instance") | .identity] == ["ir:accepts"]) and
    (.impact.affected.instances|sort)==["ir:accepts","ir:header","ir:probe"] and
    .impact.unaffected.instances==["ir:unrelated"] and .impact.unknown.count==0' "$work/note.json" >/dev/null ||
    { echo 'missing reverse reachability from accepts to header and probe' >&2; exit 1; }
note --no-library --format note --limit 2 > "$work/short"
grep -q 'candidate=4 affected=3 unaffected=1 unknown=0 .*omitted-affected=2' "$work/short"
grep -q '^Rows  direct=1 layout-ripple=0 ' "$work/short"
[[ $(wc -l < "$work/short") == 8 ]]
note --no-library --format note-json --limit 0 | jq -e '.impact.affected.omitted==3 and .impact.unaffected.omitted==1
    and .changes==[] and .impact.affected.instances==[]' >/dev/null

# Dropping an unexecuted instance leaves the trace untouched. Even when
# nothing is printed, a changed executed callee must trigger replay.
"$compiler" run "$work/old.vva" --engine interpreter --record "$work/probe" --no-library --no-store > "$work/expected"
rc=0
note --no-library --replay "$work/probe" --format json --limit 0 > "$work/replay" 2> "$work/problem" || rc=$?
[[ $rc == 1 ]]
jq -e '.replay.verdict=="refused" and .replay.intersection=={count:1,omitted:1,instances:[]}
    and (.replay.problem|startswith("E_TRACE call 1 finish "))' "$work/replay" >/dev/null
sed '/fn unrelated/d' "$work/old.vva" > "$work/new.vva"
note --no-library --replay "$work/probe" --format json | jq -e '.replay | .verdict=="preserved" and
    .changed.instances==["ir:unrelated"] and .intersection.count==0 and
    (.executed.instances|sort)==["ir:accepts","ir:header","ir:probe"]' >/dev/null
"$compiler" run "$work/new.vva" --engine interpreter --replay "$work/probe" --no-library --no-store | cmp - "$work/expected"

# Equal projections pair by ordinal. The name main now selects the other
# body even though every pair is equal and the manifest is unchanged.
printf '%s\n' 'pub fn main() -> u8 { 1u8 }' 'pub fn other() -> u8 { 2u8 }' > "$work/entries.vva"
"$compiler" ir "$work/entries.vva" --no-store -o "$work/old.vvair"
sed 's/^fn "main"/fn "_tmp"/;s/^fn "other"/fn "main"/;s/^fn "_tmp"/fn "other"/' "$work/old.vvair" > "$work/new.vvair"
"$compiler" run "$work/old.vvair" --engine interpreter --record "$work/entry" --no-store > "$work/expected"
rc=0
"$compiler" certificate "$work/new.vvair" --against "$work/old.vvair" --no-store --format json \
    --replay "$work/entry" > "$work/replay" 2> "$work/problem" || rc=$?
[[ $rc == 1 ]]
jq -e '.correspondence=="equal-whole-projection" and .replay.intersection.count==0 and
    .replay.verdict=="refused" and (.replay.problem|startswith("E_TRACE call 1 finish "))' "$work/replay" >/dev/null

# The target arrives through a parameter. Both this invoker and its forwarding
# caller must be unknown when there is no direct dependency on the change.
cat >"$work/old.vva" <<'SOURCE'
fn consume(callback: &fn(i64) -> i64) -> i64 { callback(41i64) }
fn forward(callback: &fn(i64) -> i64) -> i64 { consume(callback) }
pub fn main() -> i64 {
    let action = |value| value + 1i64;
    forward(&action)
}
SOURCE
sed 's/+ 1i64/+ 2i64/' "$work/old.vva" > "$work/new.vva"
check_note
jq -e '(.impact.unknown.instances | contains(["ir:consume","ir:forward"])) and
    (.impact.affected.instances | index("ir:main") != null)' "$work/note.json" >/dev/null

cp tests/conformance/dyn_trait/zero_sized_payloads.vva "$work/old.vva"
sed 's/{ 19 }/{ 20 }/' "$work/old.vva" > "$work/new.vva"
check_note
jq -e '(.impact.affected.instances | contains(["ir:read","ir:probe"])) and
    all(.changes[]; .identity!="ir:read")' "$work/note.json" >/dev/null

# A field rename changes nominal representation without a new layout or body.
cat >"$work/old.vva" <<'SOURCE'
struct Item { value: i64 }
struct Holder { item: Item }
fn read(holder: &Holder) -> i64 { holder.item.value }
pub fn probe() -> i64 { let h = Holder { item: Item { value: 7 } }; h.item.value }
SOURCE
sed 's/value/amount/g' "$work/old.vva" > "$work/new.vva"
check_note
jq -e '.counts.by_kind["type-identity"]>0 and .counts.modified==0 and
    (.impact.affected.instances | contains(["ir:read","ir:probe"]))' "$work/note.json" >/dev/null

cat >"$work/old.vva" <<'SOURCE'
struct Guard { value: i64 }
impl Drop for Guard { fn drop(&mut self) { self.value = 0i64; } }
fn release() { let _guard = Guard { value: 42 }; }
pub fn main() { release(); }
SOURCE
sed 's/= 0i64/= 1i64/' "$work/old.vva" > "$work/new.vva"
check_note
jq -e '(.impact.affected.instances | contains(["ir:release","ir:main"])) and
    all(.changes[]; .identity!="ir:release")' "$work/note.json" >/dev/null

cat >"$work/old.vva" <<'SOURCE'
#[requires(n <= 8usize)]
fn size(n: usize) -> usize { n }
pub fn main() {}
SOURCE
sed -e 's/8usize/7usize/' -e 's/main() {}/main(mut out: Stdout) { out.write(b"ok"); }/' "$work/old.vva" > "$work/new.vva"
check_note
jq -e 'any(.changes[]; .kind=="requires" and .identity=="ir:size" and .before!=.after) and
    any(.changes[]; .kind=="authority" and .identity=="ir:main" and
    (.after|contains("stdout_write")) and (.after|contains("grants=0:Stdout")))' "$work/note.json" >/dev/null
# Changing the nominal local can select different cleanup even when both
# complete types and both destructor definitions are present on either side.
cat >"$work/old.vva" <<'SOURCE'
struct Left { value: i64 }
struct Right { value: i64 }
impl Drop for Left { fn drop(&mut self) { self.value = 1i64; } }
impl Drop for Right { fn drop(&mut self) { self.value = 2i64; } }
fn keep() { let _x = Left { value: 0 }; let _y = Right { value: 0 }; }
fn switch() { let _choice = Left { value: 0 }; }
pub fn main() { switch(); }
SOURCE
sed 's/_choice = Left/_choice = Right/' "$work/old.vva" > "$work/new.vva"
check_note
jq -e '.counts.modified==0 and .counts.by_kind.destructor==0 and
    (.impact.affected.instances|sort)==["ir:main","ir:switch"] and
    (.impact.unaffected.instances|index("ir:keep")!=null)' "$work/note.json" >/dev/null
# The local type selects a trapping destructor. No instance body or
# destructor definition changes. A moved trap also changes finish bytes
# without changing a body. Both need replay despite an empty intersection.
refuse_finish() {
    local rc=0
    "$compiler" run "$work/new.vva" --engine interpreter --replay "$work/$1" --no-store \
        > "$work/output" 2> "$work/strict" || rc=$?
    [[ $rc == 1 && ! -s $work/output ]]
    grep -q '^E_TRACE call 1 finish arguments differ at byte ' "$work/strict"
    rc=0
    note --replay "$work/$1" --format json > "$work/replay" 2> "$work/problem" || rc=$?
    [[ $rc == 1 ]]
    cmp "$work/strict" "$work/problem"
    jq -e '.replay.intersection.count==0 and .replay.verdict=="refused"' "$work/replay" >/dev/null
}
sed -i 's/self.value = 2i64;/panic!("switched");/' "$work/old.vva" "$work/new.vva"
"$compiler" run "$work/old.vva" --engine interpreter --record "$work/cleanup" --no-store
refuse_finish cleanup
printf '%s\n' 'pub fn main() { panic!("trap"); }' > "$work/old.vva"
printf '\n%s\n' 'pub fn main() { panic!("trap"); }' > "$work/new.vva"
rc=0
"$compiler" run "$work/old.vva" --engine interpreter --record "$work/trap" --no-store 2> "$work/diagnostic" || rc=$?
[[ $rc == 1 && -s $work/diagnostic ]]
refuse_finish trap
# Opening another path keeps the authority kind. Name its immutable path
# argument and count the second read even though both receivers display as _.
cat >"$work/old.vva" <<'SOURCE'
fn load(docs: &mut ReadDirectory) -> usize {
    match docs.open("a.txt") { Ok(mut f) => match f.read_to_end() { Ok(b) => b.len(), Err(_) => 0usize }, Err(_) => 0usize }
}
pub fn main(mut docs: ReadDirectory) -> usize { load(&mut docs) }
SOURCE
sed 's/Err(_) => 0usize }$/Err(_) => match docs.open("b.txt") { Ok(mut g) => match g.read_to_end() { Ok(b) => b.len(), Err(_) => 0usize }, Err(_) => 0usize } }/' \
    "$work/old.vva" > "$work/new.vva"
check_note
jq -e '.operation_sites==[{"identity":"ir:load","origin":"local","removed":[],
    "added":["std::read_io::__valvalia_read_file_read_to_end(_)","std::read_io::__valvalia_read_open(_, \"b.txt\")"]}] and
    all(.changes[]; .kind!="authority")' "$work/note.json" >/dev/null
note --format note | grep -Fxq 'operations "load" added=["std::read_io::__valvalia_read_file_read_to_end(_)","std::read_io::__valvalia_read_open(_, \"b.txt\")"]'

# Repeated sites still count when the set of operations and paths is unchanged.
cat >"$work/old.vva" <<'SOURCE'
pub fn main(mut docs: ReadDirectory) {
    let _a = docs.open("a.txt");
    let _b = docs.open("b.txt");
    let _c = docs.open("b.txt");
}
SOURCE
sed '/let _c/c\    let _c = docs.open("a.txt");\n    let _d = docs.open("a.txt");' \
    "$work/old.vva" > "$work/new.vva"
check_note
jq -e '"std::read_io::__valvalia_read_open(_, \"a.txt\")" as $a |
    "std::read_io::__valvalia_read_open(_, \"b.txt\")" as $b |
    .operation_sites==[{"identity":"ir:main","origin":"local","removed":[$b],"added":[$a,$a]}]
    and .counts.by_kind.authority==0' "$work/note.json" >/dev/null
note --format note | grep -qx 'Operations  authority=0 ceilings=0 call-sites=3'

# A trailing field changes the layout of R. make is edited; get and probe are
# not, and their instance rows must say they changed only through the layout.
cat >"$work/old.vva" <<'SOURCE'
pub struct R { pub a: usize }
fn make(a: usize) -> R { R { a } }
fn get(r: &R) -> usize { r.a }
pub fn probe() -> usize { get(&make(1usize)) }
SOURCE
sed 's/pub struct R { pub a: usize }/pub struct R { pub a: usize, pub b: usize }/; s/R { a }/R { a, b: 0usize }/' \
    "$work/old.vva" > "$work/new.vva"
check_note
jq -e '[.changes[]|select(.kind=="instance")|{identity,edit}]==[{"identity":"ir:get","edit":"layout-ripple"},
    {"identity":"ir:make","edit":"direct"},{"identity":"ir:probe","edit":"layout-ripple"}]' "$work/note.json" >/dev/null
note --format note | grep -q '^Rows  direct=[0-9]* layout-ripple=2 '
"$compiler" run "$work/old.vva" --engine interpreter --record "$work/layout" --no-store > "$work/old-output"
note --replay "$work/layout" --format note-json | jq -e '.replay.verdict=="matched" and
    (.replay.intersection.instances|sort)==["ir:get","ir:make","ir:probe"]' >/dev/null
# An added test keeps its row (its name can be the only trace of new behaviour);
# a modified test stays folded into the Rows count.
cat >"$work/old.vva" <<'SOURCE'
fn accepts(byte: u8) -> bool { byte != 47u8 }
pub fn probe() -> bool { accepts(48u8) }
#[test]
fn plain() { assert!(accepts(48u8)); }
SOURCE
sed 's/byte != 47u8/byte != 46u8/; s/accepts(48u8)); }/accepts(49u8)); }/' "$work/old.vva" > "$work/new.vva"
printf '#[test]\nfn slash_is_accepted() { assert!(accepts(47u8)); }\n' >> "$work/new.vva"
check_note
note --format note > "$work/tests.note"
grep -q '^added "slash_is_accepted" level=checked-ir origin=test$' "$work/tests.note"
! grep -q '^"plain" ' "$work/tests.note"
grep -q '^Rows  .* folded-test=[1-9]' "$work/tests.note"
echo 'ok change note expected=17 completed=17 results=17 complete'
