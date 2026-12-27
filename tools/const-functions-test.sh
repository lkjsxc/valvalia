#!/usr/bin/env bash
# Const source qualification survives questions, cached builds and checked edits.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=${1:-target/valvalia}
case "$compiler" in /*) ;; *) compiler="$PWD/$compiler";; esac
mkdir -p target
fixture=$(mktemp -d "$PWD/target/const-functions.XXXXXX")
cleanup() {
    status=$?
    if ((status)); then
        cat "$fixture/source/main.vva" >&2
        for file in "$fixture"/*.log "$fixture"/*type "$fixture"/references; do
            [[ ! -f "$file" ]] || cat "$file" >&2
        done
    fi
    rm -rf "$fixture"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
mkdir "$fixture/source" "$fixture/store"
head -c 32 /dev/urandom > "$fixture/key"
# Each level compiles its dependency in a fresh arena. Keep this fixture
# independent of the size of the standard library.
"$compiler" test tests/fixtures/const_dependencies.vva --no-library --no-store --jobs 1 --also-default --inline-limit 64
cat > "$fixture/source/main.vva" <<'SOURCE'
const fn make(value: i64) -> i64 { value + 1i64 }
const fn answer() -> i64 { make(40i64) }
fn ordinary(value: i64) -> i64 { value + 2i64 }
fn main() -> i64 { answer() }
SOURCE
common=(main.vva --source-dir "$fixture/source" --no-library --store "$fixture/store" --store-key "$fixture/key")
publish() {
    "$compiler" build "${common[@]}" --index --stats -o "$fixture/program" > "$fixture/$1.log" 2>&1
    snapshot=$(awk '$1=="VALVALIA_SNAPSHOT" { print $2 }' "$fixture/$1.log")
    [[ ${#snapshot} == 64 ]]
}
query() {
    "$compiler" query "${common[@]}" --snapshot "$snapshot" --kind "$1" --id "$2" --limit 128 --bytes 100000
}
execute() {
    for engine in native interpreter; do
        [[ $("$compiler" run "${common[@]}" --engine "$engine") == "$1" ]]
    done
}
publish cold
query type make > "$fixture/original-type"
grep -Fq 'const fn(i64) -> i64' "$fixture/original-type"
query references answer > "$fixture/references"
grep -Fq 'make' "$fixture/references"
execute 41
publish warm
grep -Eq '"build_reused":1' "$fixture/warm.log"
printf '%s\n' '{"version":1,"operations":[{"op":"rename","id":"make","name":"increment"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/rename.log"
grep -Fq 'const fn increment' "$fixture/source/main.vva"
printf '%s\n' '{"version":1,"operations":[{"op":"replace-body","id":"increment","source":"{ value + 2i64 }"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/edit.log"
publish changed
query type increment > "$fixture/changed-type"
grep -Fq 'const fn(i64) -> i64' "$fixture/changed-type"
execute 42
before=$(sha256sum "$fixture/source/main.vva")
printf '%s\n' '{"version":1,"operations":[{"op":"replace-body","id":"increment","source":"{ ordinary(value) }"}]}' > "$fixture/request"
if "$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/rejected.log" 2>&1; then
    echo 'checked edit published a non-const call in const fn' >&2; exit 1
fi
grep -Fq 'const fn cannot call a non-const function' "$fixture/rejected.log"
[[ $(sha256sum "$fixture/source/main.vva") == "$before" ]]
printf '%s\n' '{"version":1,"operations":[{"op":"replace-item","id":"increment","source":"fn increment(value: i64) -> i64 { value + 2i64 }"}]}' > "$fixture/request"
if "$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/dequalified.log" 2>&1; then
    echo 'checked edit removed const from a const callee' >&2; exit 1
fi
grep -Fq 'const fn cannot call a non-const function' "$fixture/dequalified.log"
[[ $(sha256sum "$fixture/source/main.vva") == "$before" ]]
publish final
execute 42

# Indexed builds collect complete references and intentionally skip frontend
# checkpoints. A separate nonindexed store exercises actual header invalidation.
mkdir "$fixture/header-store"
header_build() {
    "$compiler" build main.vva --source-dir "$fixture/source" --no-library \
        --store "$fixture/header-store" --store-key "$fixture/key" --stats \
        -o "$fixture/header-program" > "$fixture/$1.log" 2>&1
}
header_build header-base
header_build header-warm
grep -Eq '"build_reused":1' "$fixture/header-warm.log"
query type ordinary > "$fixture/header-before-type"
grep -Fq 'value="fn(i64) -> i64"' "$fixture/header-before-type"
cp "$fixture/source/main.vva" "$fixture/header-before-source"
printf '%s\n' '{"version":1,"operations":[{"op":"replace-item","id":"ordinary","source":"const fn ordinary(value: i64) -> i64 { value + 2i64 }"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/header-edit.log"
perl - "$fixture/header-before-source" "$fixture/source/main.vva" <<'SOURCE_CHECK'
use strict;
use warnings;
sub read_file { open my $input, '<:raw', $_[0] or die $!; local $/; return <$input>; }
my $expected = read_file($ARGV[0]);
my $count = ($expected =~ s/^fn ordinary/const fn ordinary/mg);
die "expected one ordinary header\n" unless $count == 1;
die "qualifier edit changed other source bytes\n" unless read_file($ARGV[1]) eq $expected;
SOURCE_CHECK
header_build header-qualified
grep -Eq '"build_reused":0' "$fixture/header-qualified.log"
grep -Eq '"front_reused":0' "$fixture/header-qualified.log"
publish qualifier-meaning
query type ordinary > "$fixture/header-after-type"
grep -Fq 'value="const fn(i64) -> i64"' "$fixture/header-after-type"
header_build header-qualified-warm
grep -Eq '"build_reused":1' "$fixture/header-qualified-warm.log"
execute 42
test ! -e "$fixture/source/.valvalia-edit.pending"
cp tests/conformance/pass/inherent_associated_constant.vva "$fixture/source/main.vva"
publish associated
query references value@readiness::Ready::WRITABLE > "$fixture/references"
grep -Fq '"value@readiness::Ready::BASE"' "$fixture/references"
printf '%s\n' '{"version":1,"operations":[{"op":"rename","id":"value@readiness::Ready::BASE","name":"ORIGIN"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/associated-rename.log"
grep -Fq 'const ORIGIN: Ready' "$fixture/source/main.vva"
grep -Fq 'Self::ORIGIN' "$fixture/source/main.vva"
execute 42

# A helper body now affects other declarations' concrete array layouts. A warm
# query must retain the callee edge and editing the helper must retype the user.
cat > "$fixture/source/main.vva" <<'SOURCE'
const fn width(n: usize) -> usize { n + 1 }
fn bytes() -> [u8; width(3)] { [0u8; width(3)] }
fn main() -> i64 { bytes().len() as i64 }
SOURCE
publish dimension
query references bytes > "$fixture/references"
grep -Fq 'width' "$fixture/references"
execute 4
publish dimension-warm
grep -Eq '"build_reused":1' "$fixture/dimension-warm.log"
printf '%s\n' '{"version":1,"operations":[{"op":"replace-body","id":"width","source":"{ n + 2 }"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/width-edit.log"
publish dimension-edited
execute 5

# Type-producing calls live in type syntax. They still participate in normal
# definition queries and checked edits, as do their record reducers.
cat > "$fixture/source/main.vva" <<'SOURCE'
const fn index(n: usize) -> type { if n < 4 { u8 } else { usize } }
struct Item { tag: u8, number: u64 }
const fn packed(comptime T: type) -> usize {
    let mut n = 0usize;
    comptime for f in T.fields() { n += f.width; }
    n
}
fn bytes() -> [index(2); packed(Item)] { [0u8; 9] }
fn main() -> i64 { (bytes().len() + packed(Item)) as i64 }
SOURCE
publish staged
query type index > "$fixture/selector-type"
grep -Fq 'const fn(usize) -> type' "$fixture/selector-type"
query type packed > "$fixture/reducer-type"
grep -Fq 'const fn(comptime T: type) -> usize' "$fixture/reducer-type"
query references bytes > "$fixture/references"
grep -Fq 'packed' "$fixture/references"
grep -Fq 'index' "$fixture/references"
execute 18
printf '%s\n' '{"version":1,"operations":[{"op":"rename","id":"index","name":"select"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/selector-rename.log"
grep -Fq 'select(2)' "$fixture/source/main.vva"
execute 18

# The packed length in a caller depends on a reflected record, even if the
# reducer and the caller both keep their source bytes.
sed -i 's/number: u64/number: u16/' "$fixture/source/main.vva"
if "$compiler" check "${common[@]}" > "$fixture/stale-layout.log" 2>&1; then
    echo 'stale nine-byte array accepted after narrowing a reflected field' >&2
    exit 1
fi
grep -Fq 'E_TYPE' "$fixture/stale-layout.log"
if "$compiler" check main.vva --source-dir "$fixture/source" --no-library --no-store > "$fixture/stale-cold.log" 2>&1; then
    echo 'cold check accepted a stale layout' >&2
    exit 1
fi
cmp "$fixture/stale-layout.log" "$fixture/stale-cold.log"
sed -i 's/\[0u8; 9\]/[0u8; 3]/' "$fixture/source/main.vva"
publish narrower
execute 6
for engine in native interpreter; do
    [[ $("$compiler" run main.vva --source-dir "$fixture/source" --no-library --no-store --engine "$engine") == 6 ]]
done

# A template has one identity and one item however many copies it has. Its
# callers are the copies' callers, and an edited record needs no template edit.
cat > "$fixture/source/main.vva" <<'SOURCE'
struct Pair { low: u8, high: u8 }
struct Line { first: Pair, count: u16 }
trait Total { fn total(&self) -> usize; }
impl Total for u8 { fn total(&self) -> usize { *self as usize } }
impl Total for u16 { fn total(&self) -> usize { *self as usize + 1 } }
impl Total for Pair { fn total(&self) -> usize { sum::<Pair>(self) } }
fn sum<comptime T: type>(value: &T) -> usize {
    let mut n = 0usize;
    comptime for f in T.fields() { let part = value.(f).total(); n += part; }
    n
}
fn unused<comptime T: type>() -> usize { helper() }
fn helper() -> usize { 1 }
fn main() -> i64 { sum::<Line>(&Line { first: Pair { low: 1, high: 2 }, count: 3 }) as i64 }
SOURCE
publish template
query type sum > "$fixture/template-type"
grep -Fq 'fn<comptime T: type>(&T) -> usize' "$fixture/template-type"
query instances sum > "$fixture/template-instances"
grep -Fq '"ir:sum<Line>"' "$fixture/template-instances"
grep -Fq '"ir:sum<Pair>"' "$fixture/template-instances"
query references '<Pair as Total>::total' > "$fixture/references"
grep -Fq '"value@sum"' "$fixture/references"
execute 7
printf '%s\n' '{"version":1,"operations":[{"op":"rename","id":"sum","name":"add"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/template-rename.log"
grep -Fq 'fn add<comptime T: type>' "$fixture/source/main.vva"
grep -Fq 'add::<Line>' "$fixture/source/main.vva"
grep -Fq 'add::<Pair>' "$fixture/source/main.vva"
execute 7
publish template-renamed
printf '%s\n' '{"version":1,"operations":[{"op":"rename","id":"helper","name":"assist"}]}' > "$fixture/request"
if "$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/template-open.log" 2>&1; then
    echo 'rename skipped a use inside an uninstantiated template' >&2; exit 1
fi
printf '%s\n' '{"version":1,"operations":[{"op":"replace-body","id":"add","source":"{ let mut n = 1usize; comptime for f in T.fields() { n += value.(f).total(); } n }"}]}' > "$fixture/request"
"$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/template-edit.log"
execute 9
sed -i 's/low: u8/low: u16/' "$fixture/source/main.vva"
execute 10

# Both projections depend on a single constructor. Check that changing just
# its body invalidates the warm type and value, with no hidden parameter in
# the source signatures.
sed 's/pub fn probe()/fn main()/' tests/conformance/universes/format.vva > "$fixture/source/main.vva"
publish record
query type format > "$fixture/record-type"
grep -Fq 'const fn(usize) -> Format' "$fixture/record-type"
query type empty > "$fixture/projection-type"
grep -Fq 'comptime fn(comptime f: Format) -> f.element' "$fixture/projection-type"
execute 511
publish record-warm
grep -Eq '"build_reused":1' "$fixture/record-warm.log"
sed -i 's/element: u8, sentinel: 255/element: u16, sentinel: 256/' "$fixture/source/main.vva"
publish record-edit
execute 512
for engine in native interpreter; do
    [[ $("$compiler" run main.vva --source-dir "$fixture/source" --no-library --no-store --engine "$engine") == 512 ]]
done

# A transcribed family also needs its guard in the query signature.
sed 's/pub fn probe()/fn main()/' tests/conformance/across/macro.vva > "$fixture/source/main.vva"
publish macro-family
query type gate::least > "$fixture/macro-type"
grep -Fq 'const fn(usize) -> usize across w in 0..3 if w != 1 choose i in 0..6' "$fixture/macro-type"

# A type family and a choice both depend on their guard. Keep the first
# edit the same width so a stale body-only result would still look plausible.
sed 's/pub fn probe()/fn main()/' tests/conformance/across/jig.vva > "$fixture/source/main.vva"
publish jig
query type slot > "$fixture/slot-type"
grep -Fq 'const fn(usize) -> type across w in 0..12' "$fixture/slot-type"
query references slot > "$fixture/references"
grep -Fq 'fits' "$fixture/references"
execute 42
# Replacing a family body keeps the guard. The changed placement must
# fail on the first admitted row and leave the authored text untouched.
cp "$fixture/source/main.vva" "$fixture/jig"
printf '%s\n' '{"version":1,"operations":[{"op":"replace-body","id":"slot","source":"{ if item < 3 { w / 3 + item } else { w % 3 + (item - 2) } }"}]}' > "$fixture/request"
if "$compiler" edit "${common[@]}" --request "$fixture/request" > "$fixture/offset.log" 2>&1; then
    echo 'published a contact shifted by one position' >&2
    exit 1
fi
grep -Fq 'E_WORLD slot differs in world 3' "$fixture/offset.log"
cmp "$fixture/jig" "$fixture/source/main.vva"
header_build two-nicks
header_build two-nicks-warm
grep -Eq '"build_reused":1' "$fixture/two-nicks-warm.log"
sed -i 's/fits(w, 2)/fits(w, 3)/' "$fixture/source/main.vva"
if header_build three-nicks; then
    echo 'accepted a join when the strips can have different origins' >&2
    exit 1
fi
grep -Fq 'E_WORLD slot differs in world 1' "$fixture/three-nicks.log"

sed 's/pub fn probe()/fn main()/' tests/conformance/across/album.vva > "$fixture/source/main.vva"
publish album
query type sale > "$fixture/sale-type"
grep -Fq 'const fn(usize) -> usize across w in 0..6 if fits(w, origins) choose i in 0..5' "$fixture/sale-type"
execute 42
cp "$fixture/source/main.vva" "$fixture/album"
sed '/let (sold, kept)/a\    let second = identified.sell();' "$fixture/album" > "$fixture/source/main.vva"
if "$compiler" check "${common[@]}" > "$fixture/duplicate.log" 2>&1; then
    echo 'sold the same book twice' >&2
    exit 1
fi
grep -Fq 'E_MOVE identified' "$fixture/duplicate.log"
sed '/let identified/,$d' "$fixture/album" > "$fixture/source/main.vva"
printf '    spare\n}\n' >> "$fixture/source/main.vva"
if "$compiler" check "${common[@]}" > "$fixture/dropped.log" 2>&1; then
    echo 'dropped the exhibited book' >&2
    exit 1
fi
grep -Fq 'E_OBLIGATION cannot drop book' "$fixture/dropped.log"
sed 's/book.with_right_margin()/book/' "$fixture/album" > "$fixture/source/main.vva"
if "$compiler" check "${common[@]}" > "$fixture/no-sale.log" 2>&1; then
    echo 'sold a serial without knowing which strip starts the row' >&2
    exit 1
fi
grep -Fq 'E_WORLD_CHOICE no single candidate works in every world' "$fixture/no-sale.log"
for pair in '0 1' '1 4' '2 4' '3 1' '4 1'; do
    grep -Fq "${pair% *} fails in world ${pair#* }" "$fixture/no-sale.log"
done

# The two tags have the same fields. Cross the call boundary by changing
# just the type of read's parameter to the other emitted type number.
"$compiler" ir tests/conformance/across/identity.vva --no-store --no-library > "$fixture/identity.vvair"
"$compiler" check "$fixture/identity.vvair" --no-store
awk '
    $1 == "type" {
        if ($2 ~ /^"Tag<t[0-9]+>"$/ && $3 == "struct" && $4 == "move" && $5 == "\"value\"" && $6 == 4)
            tag[++tags] = types + 0
        ++types
    }
    $1 == "fn" { reading = $2 == "\"read\"" }
    reading && $1 == "local" && $2 == "\"a\"" && ($3 == tag[1] || $3 == tag[2]) {
        $3 = ($3 == tag[1] ? tag[2] : tag[1])
        ++changed
    }
    { print }
    END { if (tags != 2 || changed != 1) exit 1 }
' "$fixture/identity.vvair" > "$fixture/forged.vvair"
if "$compiler" check "$fixture/forged.vvair" --no-store > "$fixture/forged.log" 2>&1; then
    echo 'accepted a tag of a different column in checked IR' >&2
    exit 1
fi
grep -Fq 'E_TYPE call read argument 1 expects Tag<' "$fixture/forged.log"

# The defining unit provides an ordinary runtime entry and a family
# whose result crosses the boundary. Keep the private helper's source
# available for evaluation, with the same published runtime linkage.
mkdir "$fixture/units"
cat > "$fixture/units/units.vva" <<'SOURCE'
const UNITS: &[&str] = &["provider=provider.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=provider"];
const ENTRY: &str = "app::main";
SOURCE
cat > "$fixture/units/provider.vva" <<'SOURCE'
const fn parity(n: usize) -> usize { n % 2 }
pub const fn phase(n: usize) -> usize { parity(n) }
pub const fn tag(n: usize) -> type across w in 0..3 { w + phase(n) }
pub struct Sample<P> { pub n: usize }
pub fn read(s: Sample<tag(0)>) -> usize { s.n }
SOURCE
cat > "$fixture/units/app.vva" <<'SOURCE'
use crate::provider::{tag, Sample, read, phase};
pub fn main() -> usize {
    let item: Sample<tag(2)> = Sample { n: 42 };
    let answer = read(item) + phase(2);
    assert!(answer == 42);
    answer
}
SOURCE
unit_build() {
    "$compiler" build-units units.vva --source-dir "$fixture/units" --no-library \
        --store "$fixture/store" --store-key "$fixture/key" --stats -o "$fixture/group" > "$fixture/$1.log" 2>&1
}
unit_build units
grep -Fq 'checked=2 reused=0 emitted=2' "$fixture/units.log"
"$fixture/group"
cp "$fixture/group" "$fixture/group.before"
unit_build units-warm
grep -Fq 'checked=0 reused=2 emitted=0' "$fixture/units-warm.log"
cmp "$fixture/group.before" "$fixture/group"
sed -i 's/n % 2/n % 3/' "$fixture/units/provider.vva"
if unit_build units-change; then
    echo 'reused a column computed with an obsolete private helper' >&2
    exit 1
fi
grep -Fq 'E_WORLD provider::tag differs in world 0' "$fixture/units-change.log"
cmp "$fixture/group.before" "$fixture/group"

# The same wide operation must use the selected overflow mode when the
# interpreter computes a dimension and when the ordinary program runs.
cat > "$fixture/source/main.vva" <<'SOURCE'
const fn width(n: usize) -> usize {
    let wide = 340282366920938463463374607431768211455u128 + 1u128;
    if wide == 0u128 { n + 1 } else { n }
}
fn main() -> usize { width(20) }
SOURCE
for engine in native interpreter; do
    if "$compiler" run "${common[@]}" --debug-assertions on --engine "$engine" > "$fixture/overflow.log" 2>&1; then
        echo 'debug runtime accepted wide overflow' >&2
        exit 1
    fi
    grep -Fq ':2: R0001 integer overflow' "$fixture/overflow.log"
    [[ $("$compiler" run "${common[@]}" --debug-assertions off --engine "$engine") == 21 ]]
done
sed -i 's/{ width(20) }/{ [0u8; width(20)].len() + width(20) }/' "$fixture/source/main.vva"
for engine in native interpreter; do
    [[ $("$compiler" run "${common[@]}" --debug-assertions off --engine "$engine") == 42 ]]
done
if "$compiler" check "${common[@]}" --debug-assertions on > "$fixture/dimension-overflow.log" 2>&1; then
    echo 'debug dimension accepted wide overflow' >&2
    exit 1
fi
grep -Fq ':5:28: E_CONST_EVAL integer overflow at line 2 in width' "$fixture/dimension-overflow.log"
printf 'ok const fn: checked edits, references, qualification, warm cache, dimension and type dependencies, finite families, reflected layouts and overflow modes on both engines\n'
