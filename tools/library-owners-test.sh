#!/usr/bin/env bash
# The owner table is the generated one, and String cannot claim a method of str.
set -euo pipefail
compiler=$(realpath -- "$1")
cd "$(dirname "$0")/.."
python3 -I tools/library-owners.py check
work=$(mktemp -d); trap 'rm -rf -- "$work"' EXIT
printf 'pub fn probe() -> String { String::from("ab").repeat(2) }\n' > "$work/probe.vva"
plant() {  # NAME LINE: a library copy with LINE first in `impl String`
    cp -r library "$work/$1"
    python3 -I - "$work/$1/string.vva" "$2" <<'PY'
import sys
path, line = sys.argv[1:]
text = open(path, encoding='utf8').read()
assert text.count('\nimpl String {\n') == 1
open(path, 'w', encoding='utf8').write(text.replace('\nimpl String {\n', '\nimpl String {\n' + line + '\n'))
PY
    "$compiler" check "$work/probe.vva" --library-dir "$work/$1" --no-store > "$work/$1.log" 2>&1
}
plant claimed '    pub fn repeat(&self, count: usize) -> String { crate::str::__valvalia_repeat(self.as_str(), count) }' &
claimed=$!
plant own '    pub fn capacity(&self) -> usize { self.len() }' &
own=$!
if wait "$claimed"; then echo 'library owners: String may claim repeat' >&2; exit 1; fi
grep -q 'E_TRAIT repeat is not a method of String itself' "$work/claimed.log" || { cat "$work/claimed.log" >&2; exit 1; }
wait "$own" || { cat "$work/own.log" >&2; exit 1; }
echo 'library owners: complete, 3 of 3 checks (generated table, claimed repeat refused, own capacity accepted)'
