#!/usr/bin/env bash
# The compiler's owner table has exactly the rows of library-owners.tsv, and String cannot claim a method of str.
# The gate's container has no Python, so the rows are read back from the source instead of generated again.
set -euo pipefail
compiler=$(realpath -- "$1")
cd "$(dirname "$0")/.."
work=$(mktemp -d); trap 'rm -rf -- "$work"' EXIT
# A changed implementation header needs a fresh Rust comparison. Source
# movement, comments and strings must not invent new implementations.
perl tools/library-impls.pl
scanner="$PWD/tools/library-impls.pl"
(
    mkdir "$work/library" "$work/tools"
    mkdir -p "$work/src/elaborate"
    cp src/elaborate/where_predicates.vva "$work/src/elaborate/"
    cd "$work"
    cat > library/sample.vva <<'SOURCE'
/* impl Fake for u32 {} */
#[derive(Clone, Debug)]
pub struct Wrapper<T>(T);
impl<T: Clone> Trait for Wrapper<T> {
    fn x() { let _ = "impl Fake for u8 {}"; }
}
SOURCE
    perl "$scanner" --digest > tools/library-impls.tsv
    [[ $(awk '$1 == "library/sample.vva" { print $2 }' tools/library-impls.tsv) = 2 ]]
    echo '// impl Add<&String> for String {}' >> library/sample.vva
    perl "$scanner"
    for change in 's/T: Clone/T/' 's/Clone, Debug/Clone/' '$a impl/**/Add<&String> for String {}'; do
        sed "$change" library/sample.vva > candidate
        mv library/sample.vva saved
        mv candidate library/sample.vva
        if perl "$scanner" 2>err; then exit 1; fi
        grep -q 'impl headers changed' err
        mv saved library/sample.vva
    done
    sed -i 's/ops::Add"/ops::Sub"/' src/elaborate/where_predicates.vva
    if perl "$scanner" 2>err; then exit 1; fi
    grep -q 'impl headers changed' err
)

grep -v '^#' tools/library-owners.tsv | LC_ALL=C sort > "$work/table"
awk '
    function kebab(word,  out, at, letter) {
        for (at = 1; at <= length(word); at++) {
            letter = substr(word, at, 1)
            out = out (letter ~ /[A-Z]/ ? (at > 1 ? "-" : "") tolower(letter) : letter)
        }
        return out
    }
    /^        Owner::[A-Za-z]+ => match name [{]$/ {
        owner = $1; sub(/^Owner::/, "", owner)
        if (owner == "Str" || owner == "Slice" || owner == "Array") owner = tolower(owner)
        next
    }
    owner == "" { next }
    /^ *[(]Form::[A-Za-z]+, Elements::[A-Za-z]+[)],$/ {
        split($0, part, /Form::|, Elements::|[)]/)
        for (at = 1; at <= count; at++) print owner "\t" names[at] "\t" kebab(part[2]) "\t" kebab(part[3])
        count = 0; next
    }
    /"/ { fields = split($0, word, "\""); for (at = 2; at < fields; at += 2) names[++count] = word[at]; next }
    /^        },$/ { owner = "" }
' src/resolve/library_owners.vva | LC_ALL=C sort > "$work/source"
rows=$(wc -l < "$work/table")
[[ $rows -gt 0 ]] && cmp "$work/table" "$work/source" || { echo 'library owners: src/resolve/library_owners.vva does not have the rows of tools/library-owners.tsv' >&2; exit 1; }
printf 'pub fn probe() -> String { String::from("ab").repeat(2) }\n' > "$work/probe.vva"
plant() {  # NAME LINE: a library copy with LINE first in `impl String`
    cp -r library "$work/$1"
    LINE=$2 awk '{ print } $0 == "impl String {" { print ENVIRON["LINE"]; found++ } END { exit found != 1 }' \
        library/string.vva > "$work/$1/string.vva" || { echo 'library owners: no single impl String' >&2; return 2; }
    "$compiler" check "$work/probe.vva" --library-dir "$work/$1" --no-store > "$work/$1.log" 2>&1
}
plant claimed '    pub fn repeat(&self, count: usize) -> String { crate::str::__valvalia_repeat(self.as_str(), count) }' &
claimed=$!
plant own '    pub fn capacity(&self) -> usize { self.len() }' &
own=$!
if wait "$claimed"; then echo 'library owners: String may claim repeat' >&2; exit 1; fi
grep -q 'E_TRAIT repeat is not a method of String itself' "$work/claimed.log" || { cat "$work/claimed.log" >&2; exit 1; }
wait "$own" || { cat "$work/own.log" >&2; exit 1; }
echo "library owners: complete, 3 of 3 checks ($rows rows, claimed repeat refused, own capacity accepted)"
