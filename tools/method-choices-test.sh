#!/usr/bin/env bash
# An indexed rebuild names each unchanged dot call that now chooses another method.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
library=$PWD/library
mkdir -p target
fixture=$(mktemp -d "$PWD/target/method-choices.XXXXXX")
trap 'status=$?; wait; if ((status)); then cat "$fixture"/*/error >&2 || true; echo "method choices fixture retained: $fixture" >&2; else rm -rf -- "$fixture"; fi' EXIT
umask 077
mkdir -p "$fixture/a/store"
head -c 32 /dev/urandom > "$fixture/a/key"
source_text() {
    cat <<EOF
use std::ops::Deref;
struct Own { value: Vec<usize> }
impl Deref for Own { type Target = Vec<usize>; fn deref(&self) -> &Vec<usize> { &self.value } }
$1
fn count(w: &Own) -> usize { w.len() }
fn first(w: &Own) -> usize { $2 }
trait Say { fn say(&self) -> usize; }
impl Say for usize { fn say(&self) -> usize { *self } }
struct Held { inner: Box<dyn Say> }
impl Deref for Held { type Target = Box<dyn Say>; fn deref(&self) -> &Box<dyn Say> { &self.inner } }
fn said(h: &Held) -> usize { h.say() }
fn main() -> usize { let own = Own { value: vec![1usize, 2] }; count(&own) + first(&own) + said(&Held { inner: Box::new(3usize) }) }
EOF
}
# build CHAIN NAME EXPECTED-REPORTS NEAR FIRST: compile the program and count the reports.
build() {
    local at="$fixture/$1" found
    source_text "$4" "$5" > "$at/main.vva"
    # The record belongs to the source folder as written, so both chains call it ".".
    (cd "$at" && "$compiler" build main.vva --source-dir . --library-dir "$library" --index \
        --store "$at/store" --store-key "$at/key" -o "$at/image" > output 2> error) || return 1
    found=$(grep -c VALVALIA_METHOD_CHANGED "$at/error" || true)
    [[ $found == "$3" ]] || { echo "method-choices: $2 reported $found calls, expected $3" >&2; return 1; }
    echo "$2" >> "$at/completed"
}
near='impl Own { fn len(&self) -> usize { 99 } } impl Held { fn say(&self) -> usize { 7 } }'
build a first 0 '' 'w.iter().count()'
# Two chains go on from the first build, each in its own store.
cp -r "$fixture/a" "$fixture/b"
: > "$fixture/b/completed"
edits() {
    build a edited-elsewhere 0 '' 'w.iter().count() + 1' || return 1
    build a nearer-method 2 "$near" 'w.iter().count() + 1' || return 1
    grep -q 'main.vva:5:.*VALVALIA_METHOD_CHANGED len now calls .*Own::len after 1 dereference; the previous build called the built-in len ' "$fixture/a/error" || return 1
    grep -q 'main.vva:11:.*VALVALIA_METHOD_CHANGED say now calls .*Held::say ' "$fixture/a/error" || return 1
    build a settled 0 "$near" 'w.iter().count() + 2'
}
removal() {
    build b nearer-at-once 2 "$near" 'w.iter().count()' || return 1
    build b edited-call 0 "$near" 'w.value.len()' || return 1
    build b method-removed 2 '' 'w.value.len()'
}
edits & one=$!
removal & two=$!
failed=0
wait "$one" || failed=1
wait "$two" || failed=1
completed=$(cat "$fixture"/*/completed | wc -l)
echo "method choices expected=7 completed=$completed"
[[ $failed == 0 && $completed == 7 ]]
