#!/usr/bin/env bash
# Real source units exercise borrowed results, imported cleanup, and narrow effects.
set -euo pipefail
cd "$(dirname "$0")/.."
unit_compiler=$(realpath "${VALVALIA_BINARY:-target/valvalia}")
mkdir -p target
unit_fixture=$(mktemp -d target/unit-boundaries.XXXXXX)
unit_key_root=$(mktemp -d /tmp/valvalia-unit-boundary-key.XXXXXX)
unit_cleanup() {
    local result=$?
    if (( result != 0 )); then
        for diagnostic in "$unit_fixture"/*.err; do
            [[ -f $diagnostic ]] || continue
            printf '%s\n' "$diagnostic" >&2
            cat "$diagnostic" >&2
        done
    fi
    rm -rf "$unit_fixture" "$unit_key_root"
}
trap unit_cleanup EXIT
trap 'exit 130' HUP INT TERM
mkdir "$unit_fixture/store"
unit_key=$(XDG_STATE_HOME="$unit_key_root" sh tools/store-key.sh)
unit_root=$(realpath "$unit_fixture")
cat > "$unit_root/units.vva" <<'SOURCE'
const UNITS: &[&str] = &["provider=provider.vva", "bridge=bridge.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["bridge=provider", "app=bridge"];
const ENTRY: &str = "app::main";
SOURCE
cat > "$unit_root/provider.vva" <<'SOURCE'
pub struct Pair { pub left: i64, pub right: i64 }
pub fn first<'a>(value: &'a Pair) -> &'a i64 { &value.left }
pub struct Mark { out: Stdout, tag: u8 }
impl Drop for Mark { fn drop(&mut self) { self.out.write(b"A"); self.out.write(&[self.tag]); } }
pub fn marker(out: Stdout) -> Mark {
    Mark { out, tag: b'B' }
}
SOURCE
cat > "$unit_root/bridge.vva" <<'SOURCE'
pub fn borrowed<'a>(value: &'a crate::provider::Pair) -> &'a i64 {
    crate::provider::first(value)
}
pub fn relay(out: Stdout) -> crate::provider::Mark {
    crate::provider::marker(out)
}
SOURCE
cat > "$unit_root/app.vva" <<'SOURCE'
pub fn main(out: Stdout) {
    let pair = crate::provider::Pair { left: 17i64, right: 25i64 };
    let first = crate::bridge::borrowed(&pair);
    assert_eq!(*first, 17i64);
    let mark = crate::bridge::relay(out);
    drop(mark);
}
SOURCE
unit_options=(units.vva --source-dir "$unit_root" --store "$unit_root/store" --store-key "$unit_key" --stats)
"$unit_compiler" build-units "${unit_options[@]}" --grant out -o "$unit_root/program" > "$unit_root/cold.out" 2> "$unit_root/cold.err"
[[ $("$unit_root/program") == AB ]]
"$unit_compiler" build-units "${unit_options[@]}" --grant out -o "$unit_root/warm" > "$unit_root/warm.out" 2> "$unit_root/warm.err"
grep -Fq -- 'checked=0 reused=3 emitted=0' "$unit_root/warm.out"
cmp "$unit_root/program" "$unit_root/warm"
# The same public interface must link the freshly checked implementation.
sed -i "s/tag: b'B'/tag: b'C'/" "$unit_root/provider.vva"
"$unit_compiler" build-units "${unit_options[@]}" --grant out -o "$unit_root/edited" > "$unit_root/edit.out" 2> "$unit_root/edit.err"
grep -Fq -- 'checked=1 reused=2 emitted=1' "$unit_root/edit.out"
[[ $("$unit_root/edited") == AC ]]
# A narrow capability remains required when its only effect is an imported Drop.
if "$unit_compiler" build-units "${unit_options[@]}" -o "$unit_root/edited" > "$unit_root/grant.out" 2> "$unit_root/grant.err"; then
    echo 'ungranted imported capability was accepted' >&2
    exit 1
fi
[[ $("$unit_root/edited") == AC ]]
# A caller cannot mutate the owner while an imported returned field is live.
sed -i -e 's/let pair =/let mut pair =/' \
    -e 's/assert_eq!(\*first, 17i64);/pair.left = 19i64; assert_eq!(*first, 17i64);/' "$unit_root/app.vva"
if "$unit_compiler" build-units "${unit_options[@]}" --grant out -o "$unit_root/edited" > "$unit_root/borrow.out" 2> "$unit_root/borrow.err"; then
    echo 'mutation through a live imported returned view was accepted' >&2
    exit 1
fi
[[ $("$unit_root/edited") == AC ]]
# A contract over a recursive type names the type at which a view leaves the
# recursion. Units number types differently, so unused types in either unit move
# that number. Every padding must give the same verdicts and output. When units
# copied the number, `store 10 2` took M for N and the last read printed 9.
unit_knots() {
    local function=$1 provider_types=$2 app_types=$3 root="$unit_root/knots-$1-$2-$3" result=0 index program declaration call
    case $function in
        store)
            declaration="pub fn store<'x, 'y>(m: &mut M<'x, 'y>, v: &'y usize) { m.kids[0usize].view = v; }"
            call='let mut m = M { view: &other, kids: vec![N { view: &zero, kids: Vec::new() }] }; store(&mut m, &n); let view: &usize = m.kids[0usize].view;' ;;
        make)
            declaration="pub fn make<'x, 'y>(x: &'x usize, y: &'y usize) -> M<'x, 'y> { M { view: x, kids: vec![N { view: y, kids: Vec::new() }] } }"
            call='let m = make(&other, &n); let view: &usize = m.kids[0usize].view;' ;;
        view)
            declaration="pub fn view<'a, 'x, 'y>(m: &'a M<'x, 'y>) -> &'y usize { m.kids[0usize].view }"
            call='let m = M { view: &other, kids: vec![N { view: &n, kids: Vec::new() }] }; let view = view(&m);' ;;
        keep)
            # Views of an argument passed by value: the write summary selects
            # them by class too, through the recursion, a vector and a box.
            declaration="pub fn keep<'x, 'y>(m: M<'x, 'y>) -> M<'x, 'y> { m }
pub fn list<'a>(v: Vec<&'a usize>) -> Vec<&'a usize> { v }
pub fn one<'a>(v: Box<&'a usize>) -> Box<&'a usize> { v }"
            call='let v = crate::tree::list(vec![&n]); let b = crate::tree::one(Box::new(v[0usize]));
    let m = keep(M { view: &other, kids: vec![N { view: *b, kids: Vec::new() }] }); let view: &usize = m.kids[0usize].view;
    drop(v); drop(b);' ;;
    esac
    mkdir -p "$root/store"
    cat > "$root/units.vva" <<'SOURCE'
const UNITS: &[&str] = &["tree=tree.vva", "app=app.vva"];
const DEPENDS: &[&str] = &["app=tree"];
const ENTRY: &str = "app::main";
SOURCE
    {
        echo "pub struct M<'x, 'y> { pub view: &'x usize, pub kids: Vec<N<'x, 'y>> }"
        echo "pub struct N<'x, 'y> { pub view: &'y usize, pub kids: Vec<M<'x, 'y>> }"
        echo "$declaration"
        for ((index = 10; index < 10 + provider_types; index += 1)); do
            printf "pub struct C%d<'x> { pub v: &'x usize }\npub fn p%d<'x>(c: C%d<'x>) -> usize { *c.v }\n" "$index" "$index" "$index"
        done
    } > "$root/tree.vva"
    for program in kept written; do
        {
            for ((index = 0; index < app_types; index += 1)); do printf 'struct Y%d { v: usize }\n' "$index"; done
            printf 'use crate::tree::{M, N, %s};\npub fn main(mut out: Stdout) {\n' "$function"
            echo '    let zero = 0usize; let mut n = 5usize; let mut other = zero;'
            printf '    %s\n    drop(m);\n    other += 1usize;\n' "$call"
            if [[ $program == written ]]; then echo '    n = 9usize;'; fi
            printf '    let text = format!("{} {}\\n", *view, other);\n    n += 1usize;\n'
            printf '    if n > 5usize { out.write(text.as_bytes()); }\n}\n'
        } > "$root/app.vva"
        if "$unit_compiler" build-units units.vva --source-dir "$root" --store "$root/store" --store-key "$unit_key" \
            --grant out -o "$root/$program" > "$root/$program.out" 2> "$root/$program.err"; then
            index=$("$root/$program")
            [[ $program == kept && $index == '5 1' ]] || { echo "$root: $program was built and prints $index" >&2; result=1; }
        elif [[ $program == kept ]] || ! grep -Fq 'E_BORROW n conflicts with shared borrow held by view' "$root/$program.err"; then
            echo "$root: $program" >&2; cat "$root/$program.err" >&2; result=1
        fi
    done
    return "$result"
}
unit_failed=0
unit_lane() {
    local result=0
    while (( $# )); do unit_knots "$1" "$2" "$3" || result=1; shift 3; done
    return "$result"
}
unit_lane make 10 2 store 0 0 & unit_first=$!
unit_lane view 10 2 keep 10 2 & unit_second=$!
unit_lane store 10 2 store 10 0 || unit_failed=1
wait "$unit_first" || unit_failed=1
wait "$unit_second" || unit_failed=1
(( unit_failed == 0 ))
printf 'ok source unit boundaries: returned views, imported Drop, narrow effects, fresh implementations, contracts of recursive types\n'
