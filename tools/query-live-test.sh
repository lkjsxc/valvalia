#!/usr/bin/env bash
# valvalia query without a store: it reads the source now, answers for a program the
# compiler refuses from what resolved, and a refusal prints the next command.
# Each `next:` command is run as printed and has to answer. A source that cannot be
# indexed has no such command: its refusal names the place to correct.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
fixture=$(realpath "$(mktemp -d target/query-live.XXXXXX)")
trap 'rm -rf "$fixture"' EXIT
umask 077
export HOME="$fixture/home" XDG_CACHE_HOME="$fixture/cache"
mkdir "$HOME" "$XDG_CACHE_HOME"
# Explicit modes run the original 33 cases. The normal gate starts cold
# and continues with the catalog regression cases below.
mode=${2:-all}
case $mode in all|--cold|--warm|--no-store) ;; *) exit 2 ;; esac
expected=33
cases=0
name=setup
fail() {
    printf 'query-live case %s: %s\n' "$name" "$*" >&2
    for file in out error next.out next.error; do
        [[ -s "$fixture/$file" ]] && { echo "--- $file" >&2; head -c 3000 "$fixture/$file" >&2; echo >&2; }
    done
    exit 1
}
begin() { name=$1; cases=$((cases + 1)); rm -f "$fixture/out" "$fixture/error" "$fixture/next.out" "$fixture/next.error"; }
# Preserve the explicit snapshot and missing-store controls in every mode.
run_compiler() {
    if [[ $mode == --no-store && $1 == query ]]; then
        local arg
        for arg in "$@"; do
            case $arg in --store|--store-key|--no-store) "$compiler" "$@"; return ;; esac
        done
        set -- "$@" --no-store
    fi
    "$compiler" "$@"
}
# Only these two original source trees have reusable library catalogs.
prime() {
    [[ $mode == --warm ]] || return 0
    "$compiler" query "$@" --kind problems --stats > "$fixture/out" 2> "$fixture/error" || fail 'cache fill'
    has '"live_catalog_reused":0' error
    "$compiler" query "$@" --kind problems --stats > "$fixture/next.out" 2> "$fixture/next.error" || fail 'cache read'
    has '"live_catalog_reused":1' next.error
    cmp "$fixture/out" "$fixture/next.out" || fail 'warm problems differ'
}
# ask ARGS: the query has to answer.
ask() {
    run_compiler query "$@" > "$fixture/out" 2> "$fixture/error" || fail "refused: query $*"
    [[ ! -s "$fixture/error" ]] || fail "an answer wrote to stderr: query $*"
}
# refused CODE ARGS: the query has to refuse with CODE, write nothing to stdout and name a next command.
refused() {
    local code=$1 status=0
    shift
    run_compiler query "$@" > "$fixture/out" 2> "$fixture/error" || status=$?
    [[ $status == 1 ]] || fail "expected exit 1, got $status: query $*"
    [[ ! -s "$fixture/out" ]] || fail "a refusal wrote to stdout: query $*"
    grep -q "$code" "$fixture/error" || fail "expected $code: query $*"
    grep -q 'next: valvalia ' "$fixture/error" || fail "the refusal names no next command: query $*"
}
# follow: run the next command of the last refusal as printed. The command is the last thing on its
# line, so the rest of the line is run whole. It has to answer.
follow() {
    local command
    command=$(sed -n 's/.*next: valvalia //p' "$fixture/error" | head -n 1)
    [[ -n $command ]] || fail 'no next command to run'
    (cd "$fixture" && eval "run_compiler $command") > "$fixture/next.out" 2> "$fixture/next.error" \
        || fail "the next command was refused: valvalia $command"
    grep -q $'\tfact=continuation\t' "$fixture/next.out" || fail "the next command gave no answer: valvalia $command"
}
has() { grep -Fq -- "$1" "$fixture/${2:-out}" || fail "missing in ${2:-out}: $1"; }
lacks() { if grep -Fq -- "$1" "$fixture/${2:-out}"; then fail "unexpected in ${2:-out}: $1"; fi; }

# A program that checks.
good="$fixture/good"
mkdir -p "$good"
cat > "$good/main.vva" <<'SOURCE'
mod ledger;
pub fn main() -> i64 { ledger::total(&ledger::Ledger { entries: 3 }) }
SOURCE
cat > "$good/ledger.vva" <<'SOURCE'
pub struct Ledger { pub entries: i64 }
pub fn total(ledger: &Ledger) -> i64 { ledger.entries + bonus() }
fn bonus() -> i64 { 4 }
pub fn spare() -> i64 { 9 }
SOURCE
plain=(main.vva --source-dir "$good" --no-library)

begin live-outline
ask "${plain[@]}" --kind file-outline --id ledger.vva
has $'"type@ledger::Ledger"\tlevel=source-claim\tfact=signature'
has $'"value@ledger::total"\tlevel=source-claim\tfact=signature'
has 'validation=compiled-in-this-run current-check=passed snapshot=live'
has 'freshness=read-in-this-run'
has 'selection=live'
lacks 'problems='

begin live-checked-facts
ask "${plain[@]}" --kind callers --id ledger::bonus
has $'level=checked-ir\tfact=callers'
has 'ledger::total'

begin live-find
ask "${plain[@]}" --kind find --id total
has $'"value@ledger::total"\tlevel=source-claim\tfact=signature'
has $'"value@ledger::total"\tlevel=source-claim\tfact=item'
ask "${plain[@]}" --kind find --id LEDGER
has $'"type@ledger::Ledger"\tlevel=source-claim\tfact=signature'
has $'ledger.vva"\tlevel=source-claim\tfact=file'

begin live-files
ask "${plain[@]}" --kind files
has $'main.vva"\tlevel=source-claim\tfact=file'
has $'ledger.vva"\tlevel=source-claim\tfact=file'

begin live-no-problems
ask "${plain[@]}" --kind problems
has $'"crate"\tlevel=protocol\tfact=no-problems'
ask "${plain[@]}" --kind problems --id ledger::total
has $'"value@ledger::total"\tlevel=protocol\tfact=no-problems\tclaim=the-compiler-accepted-the-indexed-source'

begin no-source
refused E_USAGE --kind file-outline --id main.vva --source-dir "$good" --no-library
follow
grep -Fq $'"value@main"\tlevel=source-claim\tfact=signature' "$fixture/next.out" || fail 'the next command did not outline main.vva'

# Without an entry file, and with a question that names no file, no command can be printed whole.
begin no-entry
status=0
run_compiler query --kind files --no-library > "$fixture/out" 2> "$fixture/error" || status=$?
[[ $status == 1 && ! -s "$fixture/out" ]] || fail 'a query without an entry file was answered'
has 'E_USAGE' error
has 'fix: write the path of that file right after the word query, then ask again' error
lacks 'next: ' error
lacks 'ENTRY' error

# An entry file that is not there is refused, with the library as without it.
begin missing-entry
missing_entry() {
    status=0
    run_compiler query absent.vva --source-dir "$good" "$@" --kind files > "$fixture/out" 2> "$fixture/error" || status=$?
    [[ $status == 1 && ! -s "$fixture/out" ]] || fail "a missing entry file was answered: $*"
    has 'E_QUERY_SOURCE there is no file ' error
    has 'absent.vva: query takes' error
    has 'fix: write the path of that file' error
    lacks 'next: ' error
}
missing_entry --no-library
missing_entry

begin guessed-identity
refused E_QUERY_ID "${plain[@]}" --kind neighborhood --id Ledger::total
has 'E_QUERY_ID no declaration is indexed as "Ledger::total"; declarations named "total": "value@ledger::total"; next: valvalia query main.vva' error
follow
grep -Fq $'"value@ledger::total"\tlevel=source-claim\tfact=signature' "$fixture/next.out" || fail 'the next command did not give the definition'
grep -Fq $'"value@ledger::bonus"\tlevel=checked-ir\tfact=callees' "$fixture/next.out" || fail 'the next command did not give the callees'
grep -Fq 'users-coverage=recorded-sites checked-instance-coverage=demanded source-freshness=read-in-this-run' "$fixture/next.out" \
    || fail 'the neighborhood of a live answer does not say that the source was read in this run'

begin guessed-file
refused E_QUERY_ID "${plain[@]}" --kind file-outline --id src/ledger.vva
has 'indexed files named "ledger": "ledger.vva"' error
follow
grep -Fq $'"value@ledger::total"\tlevel=source-claim\tfact=signature' "$fixture/next.out" || fail 'the next command did not outline ledger.vva'
refused E_QUERY_ID "${plain[@]}" --kind file-outline --id src/ledger/mod.vva
has 'indexed files named "ledger": "ledger.vva"' error
follow

# Of several declarations of one name the next command asks one under the owner that was
# typed, whatever its case. When that owner holds none, or the name differs in case, no
# declaration is chosen: the next command lists them.
begin guessed-owner
mkdir -p "$fixture/owners"
printf '%s\n' 'mod first;' 'mod second;' 'mod inner { pub fn deep() -> i64 { 5 } }' \
    'pub fn main() -> i64 { first::count() + second::count() + inner::deep() }' > "$fixture/owners/main.vva"
printf '%s\n' 'pub fn count() -> i64 { 1 }' > "$fixture/owners/first.vva"
printf '%s\n' 'pub fn count() -> i64 { 2 }' > "$fixture/owners/second.vva"
owners=(main.vva --source-dir "$fixture/owners" --no-library)
refused E_QUERY_ID "${owners[@]}" --kind item --id Second::count
has 'declarations named "count": "value@second::count", "value@first::count"; any of these identities can be asked; next: valvalia query main.vva' error
has '--kind item --id value@second::count' error
follow
grep -Fq $'"value@second::count"\tlevel=source-claim\tfact=text' "$fixture/next.out" || fail 'the next command did not ask under the typed owner'
refused E_QUERY_ID "${owners[@]}" --kind item --id third::count
has 'none of them is under "third"; next: valvalia query main.vva' error
has '--kind find --id count' error
lacks 'built into the compiler' error
follow
grep -Fq $'"value@first::count"\tlevel=source-claim\tfact=signature' "$fixture/next.out" || fail 'the next command did not list the declarations'
refused E_QUERY_ID "${owners[@]}" --kind item --id 'Vec<T>::count'
has 'none of them is under "Vec" (Vec is built into the compiler and no file declares it' error
follow
refused E_QUERY_ID "${owners[@]}" --kind neighborhood --id second::Count
has 'no indexed declaration is named "Count"; these differ from it in case: "value@' error
has '::count"; next: valvalia query main.vva' error
has '--kind find --id Count' error
follow
# A guessed path and one declaration of the name: that declaration is what the name means.
refused E_QUERY_ID "${owners[@]}" --kind item --id third::deep
has 'declarations named "deep": "value@inner::deep"; next: valvalia query main.vva' error
has '--kind item --id value@inner::deep' error
follow
grep -Fq $'"value@inner::deep"\tlevel=source-claim\tfact=text' "$fixture/next.out" || fail 'the next command did not ask the one declaration of the name'
# With a longer path find looks up the last name only, and says so in a line of its own.
ask "${owners[@]}" --kind find --id third::deep
has $'"deep"\tlevel=protocol\tfact=name-only\ttyped="third::deep" looked-up="deep"'
has $'"value@inner::deep"\tlevel=source-claim\tfact=signature'
ask "${owners[@]}" --kind find --id deep
lacks 'fact=name-only'
# No file has the name, but a module written inside another file does.
refused E_QUERY_ID "${owners[@]}" --kind file-outline --id inner.vva
has 'no indexed file is named "inner"; declarations of that name, whatever its case, are in other files: "type@inner"; next: valvalia query main.vva' error
has '--kind find --id inner' error
follow
grep -Fq $'"type@inner"\tlevel=source-claim\tfact=signature' "$fixture/next.out" || fail 'the next command did not find the module'
refused E_QUERY_ID "${owners[@]}" --kind item --id std::vec::Vec
has 'no indexed declaration is named "Vec" (Vec is built into the compiler and no file declares it' error
follow

begin unknown-file
refused E_QUERY_ID "${plain[@]}" --kind file-outline --id src/nothing.vva
has 'E_QUERY_ID no file outline for "src/nothing.vva"' error
has 'no indexed file is named "nothing"; next: valvalia query main.vva' error
has '--kind files --limit 500 --bytes 65536' error
follow
grep -Fq $'ledger.vva"\tlevel=source-claim\tfact=file' "$fixture/next.out" || fail 'the next command did not list the files'
refused E_QUERY_ID "${plain[@]}" --kind item --id ledger.vva
has '--kind item asks about a declaration, and "ledger.vva" is a file' error
follow

begin nothing-named
refused E_QUERY_ID "${plain[@]}" --kind item --id nowhere::absent
has 'no indexed declaration is named "absent"' error
follow
refused E_QUERY_ID "${plain[@]}" --kind find --id absent
has 'no indexed declaration or file is named "absent"' error
follow

begin bound
refused E_QUERY_BOUND "${plain[@]}" --kind file-outline --id ledger.vva --bytes 200
has '--bytes ' error
has 'the first line, the first fact and the cursor that continues the answer take ' error
has ' bytes, and --bytes allows 200; the usual bound is 16384; next: ' error
has '--bytes 16384' error
follow

# A kind that does not exist: the next command is one that answers for what was typed.
begin unknown-kind
refused E_QUERY_KIND "${plain[@]}" --kind where --id ledger::total
has 'neighborhood|find|files|problems|' error
has '--kind neighborhood --id ledger::total' error
follow
refused E_QUERY_KIND "${plain[@]}" --kind where --id nowhere::total
has '--kind find --id total' error
follow
refused E_QUERY_KIND "${plain[@]}" --kind where --id nowhere::missing
has '--kind outline --id crate' error
follow
refused E_QUERY_KIND "${plain[@]}" --kind where --id ledger.vva
has '--kind file-outline --id ledger.vva' error
follow

begin cursor
ask "${plain[@]}" --kind file-outline --id ledger.vva --limit 1
cursor=$(sed -n 's/.*\tcursor=\([0-9a-f]*\) .*/\1/p' "$fixture/out")
[[ -n $cursor ]] || fail 'the first page gave no cursor'
first=$(sed -n 2p "$fixture/out")
ask "${plain[@]}" --kind file-outline --id ledger.vva --limit 1 --cursor "$cursor"
[[ $(sed -n 2p "$fixture/out") != "$first" ]] || fail 'the cursor repeated the first fact'
printf '%s\n' 'pub fn later() -> i64 { 1 }' >> "$good/ledger.vva"
refused E_QUERY_CURSOR "${plain[@]}" --kind file-outline --id ledger.vva --limit 1 --cursor "$cursor"
follow

# Programs that resolve and are refused, one for each stage that can refuse them.
refused_program() {
    local project=$1 body=$2
    mkdir -p "$project"
    cat > "$project/main.vva" <<'SOURCE'
mod desk;
pub fn main() -> i64 { desk::serve(2) }
SOURCE
    {
        printf '%s\n' 'pub struct Desk { pub stock: i64 }' 'impl Desk {'
        printf '    %s\n' "$body"
        printf '%s\n' '}' 'pub fn serve(wanted: i64) -> i64 { let mut desk = Desk { stock: 5 }; desk.take(wanted) }' \
            'pub fn untouched() -> i64 { 7 }'
    } > "$project/desk.vva"
}
# refused_answers PROJECT CODE: the outline answers and marks take, problems lists it, checked kinds say why they are empty.
refused_answers() {
    local project=$1 code=$2
    local common=(main.vva --source-dir "$project" --no-library) block
    ask "${common[@]}" --kind file-outline --id desk.vva
    has 'current-check=refused'
    has 'checked-ir=unavailable'
    has "first-problem=\"$project/desk.vva:3:"
    has "$code"
    has $'"value@desk::untouched"\tlevel=source-claim\tfact=signature'
    has $'level=compiler\tfact=refused\tinside="desk::Desk::take"'
    ask "${common[@]}" --kind problems
    has $'"desk::Desk::take"\tlevel=compiler\tfact=refused'
    has "line=3 column="
    has "code=$code"
    ask "${common[@]}" --kind item --id desk::Desk::take
    has $'"desk::Desk::take"\tlevel=source-claim\tfact=text'
    has $'"desk::Desk::take"\tlevel=compiler\tfact=refused'
    ask "${common[@]}" --kind file-outline --id desk.vva
    block=$(sed -n 's/^"\(impl:desk::Desk[^"]*\)"\tlevel=source-claim\tfact=signature.*/\1/p' "$fixture/out" | head -n 1)
    [[ -n $block ]] || fail 'the outline of desk.vva names no impl block'
    ask "${common[@]}" --kind outline --id "$block"
    has $'"desk::Desk::take"\tlevel=compiler\tfact=refused'
    ask "${common[@]}" --kind callers --id desk::untouched
    has $'fact=unavailable\tkind=callers reason=the-compiler-refused-this-source see=problems'
    lacks 'level=checked-ir'
    ask "${common[@]}" --kind neighborhood --id desk::Desk::take
    has $'"desk::Desk::take"\tlevel=source-claim\tfact=text'
    has 'users-coverage=resolved-names-only checked-instance-coverage=none source-freshness=read-in-this-run'
    has $'fact=unavailable\tkind=checked-signature reason=the-compiler-refused-this-source see=problems'
    lacks 'no-demanded-checked-instance'
    lacks 'level=checked-ir'
    # A call by path is settled by name resolution. A method call needs a type to find its
    # target, so it is not recorded, and the empty answer says that it proves no absence.
    ask "${common[@]}" --kind uses --id desk::serve
    has 'value@main'
    ask "${common[@]}" --kind uses --id desk::Desk::take
    has $'fact=empty-indexed-result\tkind=uses claim=resolved-names-only not-recorded=uses-that-need-a-type-such-as-method-calls reason=the-compiler-refused-this-source'
    lacks 'value@desk::serve'
    # No refusal under a declaration of a refused program is not a check passed.
    ask "${common[@]}" --kind problems --id desk::untouched
    has $'"value@desk::untouched"\tlevel=protocol\tfact=empty-indexed-result\tkind=problems claim=no-refusal-is-placed-in-this-declaration checked=no'
    lacks 'fact=refused'
}

begin refused-method
refused_program "$fixture/method" 'pub fn take(&mut self, wanted: i64) -> i64 { self.stock.shrink_by(wanted) }'
refused_answers "$fixture/method" E_UNSUPPORTED

begin refused-type
refused_program "$fixture/type" 'pub fn take(&mut self, wanted: i64) -> i64 { let left: bool = self.stock - wanted; self.stock }'
refused_answers "$fixture/type" E_TYPE

begin refused-borrow
refused_program "$fixture/borrow" 'pub fn take(&mut self, wanted: i64) -> i64 { let held = &mut self.stock; self.stock = wanted; *held }'
refused_answers "$fixture/borrow" E_BORROW

# An impl block is named with a hash of its members' names. A stale one is answered with the blocks of its type.
begin stale-block
refused E_QUERY_ID main.vva --source-dir "$fixture/method" --no-library --kind outline --id 'impl:desk::Desk#0123456789abcdef'
has 'the hash changes when a member is added, removed or renamed; --kind impls lists the blocks of "type@desk::Desk" as they are now; next: valvalia query main.vva' error
has '--kind impls --id type@desk::Desk' error
follow
grep -q $'^"impl:desk::Desk#[0-9a-f]*"\tlevel=source-claim\tfact=impls' "$fixture/next.out" || fail 'the next command did not list the impl block'

# An impl block is found under the name of its type. A name that a typed owner which is a type does
# not hold is not answered with a declaration of another owner: the next command lists what the type has.
begin owner-holds-none
ask main.vva --source-dir "$fixture/method" --no-library --kind find --id Desk
has $'"type@desk::Desk"\tlevel=source-claim\tfact=signature'
grep -q $'^"impl:desk::Desk#[0-9a-f]*"\tlevel=source-claim\tfact=signature' "$fixture/out" || fail 'find did not list the impl block of the type'
[[ $(grep -n $'^"type@desk::Desk"\t' "$fixture/out" | head -n 1 | cut -d: -f1) -lt $(grep -n $'^"impl:desk::Desk#' "$fixture/out" | head -n 1 | cut -d: -f1) ]] \
    || fail 'find listed an impl block before the type it is for'
lacks 'built-in='
refused E_QUERY_ID main.vva --source-dir "$fixture/method" --no-library --kind item --id desk::Desk::main
has 'declarations named "main": "value@main"; none of them is under "Desk"; next: valvalia query main.vva' error
has '--kind find --id Desk' error
lacks '--id value@main' error
follow
grep -q $'^"impl:desk::Desk#[0-9a-f]*"\tlevel=source-claim\tfact=signature' "$fixture/next.out" || fail 'the next command did not list what the owner has'

# A refused program is never published; the stored question says how to ask without a store.
begin refused-not-published
mkdir -p "$fixture/store"
head -c 32 /dev/urandom > "$fixture/key"
stored=(--store "$fixture/store" --store-key "$fixture/key")
if "$compiler" build main.vva --source-dir "$fixture/method" --no-library "${stored[@]}" --index -o "$fixture/image" \
    > "$fixture/out" 2> "$fixture/error"; then fail 'a refused program was built'; fi
lacks VALVALIA_SNAPSHOT
has 'E_QUERY_INDEX no index was published because the program is refused; with no store the source is read now; next: valvalia query main.vva' error
follow
grep -Fq $'"desk::Desk::take"\tlevel=compiler\tfact=refused' "$fixture/next.out" || fail 'the next command of the refused build did not list the problem'
refused E_QUERY_SNAPSHOT main.vva --source-dir "$fixture/method" --no-library "${stored[@]}" --kind file-outline --id desk.vva
has 'or ask with no store, where the source is read now; next: valvalia query main.vva' error
has 'publish an index first with: valvalia build main.vva ' error
follow
grep -Fq 'current-check=refused' "$fixture/next.out" || fail 'the next command did not read the refused source'

# A name that does not resolve inside a body refuses the program and leaves its declarations.
begin unresolved-in-body
mkdir -p "$fixture/body"
printf '%s\n' 'pub fn main() -> i64 { missing::thing() }' 'pub fn other() -> i64 { 2 }' > "$fixture/body/main.vva"
ask main.vva --source-dir "$fixture/body" --no-library --kind file-outline --id main.vva
has 'current-check=refused'
has $'"value@other"\tlevel=source-claim\tfact=signature'
has $'"value@main"\tlevel=compiler\tfact=refused'
has 'line=1 column=24 code=E_NAME'

# A program that does not parse, or whose imports or modules do not resolve, is not indexed.
# No command answers before the source is corrected: the refusal names the place and no command.
begin unresolved
mkdir -p "$fixture/unresolved"
printf '%s\n' 'use nowhere::Thing;' 'pub fn main() -> i64 { 1 }' > "$fixture/unresolved/main.vva"
status=0
run_compiler query main.vva --source-dir "$fixture/unresolved" --no-library --kind file-outline --id main.vva \
    > "$fixture/out" 2> "$fixture/error" || status=$?
[[ $status == 1 && ! -s "$fixture/out" ]] || fail 'an unresolved program was answered'
has 'E_IMPORT' error
has 'E_QUERY_SOURCE' error
has 'fix: correct ' error
has 'main.vva:1:1, then ask again' error
lacks 'next: ' error

begin missing-module
mkdir -p "$fixture/module"
printf '%s\n' 'mod absent;' 'pub fn main() -> i64 { 1 }' > "$fixture/module/main.vva"
status=0
run_compiler query main.vva --source-dir "$fixture/module" --no-library --kind files \
    > "$fixture/out" 2> "$fixture/error" || status=$?
[[ $status == 1 && ! -s "$fixture/out" ]] || fail 'a program with a missing module was answered'
has 'E_MODULE_MISSING' error
has 'E_QUERY_SOURCE' error
has 'main.vva:1:1, then ask again' error
lacks 'next: ' error

begin unresolved-library
mkdir -p "$fixture/lost"
printf '%s\n' 'use std::collections::VecDeque;' 'use nowhere::Thing;' 'pub fn main() -> i64 { 1 }' > "$fixture/lost/main.vva"
prime main.vva --source-dir "$fixture/lost"
ask main.vva --source-dir "$fixture/lost" --kind find --id VecDeque
has 'current-check=refused'
has 'indexed=library-only reason=the-program-does-not-parse-or-resolve'
has "first-problem=\"$fixture/lost/main.vva:2:"
has $'"type@std::vec_deque::VecDeque"\tlevel=source-claim\tfact=signature'
ask main.vva --source-dir "$fixture/lost" --kind problems
has $'"crate"\tlevel=compiler\tfact=refused'
has 'line=2 column='
refused E_QUERY_ID main.vva --source-dir "$fixture/lost" --kind item --id main
has 'only the library is indexed, because the program does not parse or resolve' error
follow

begin unparsed
mkdir -p "$fixture/unparsed"
printf '%s\n' 'pub fn main() -> i64 { 1 + }' > "$fixture/unparsed/main.vva"
status=0
run_compiler query main.vva --source-dir "$fixture/unparsed" --no-library --kind file-outline --id main.vva \
    > "$fixture/out" 2> "$fixture/error" || status=$?
[[ $status == 1 && ! -s "$fixture/out" ]] || fail 'an unparsed program was answered'
has 'E_PARSE' error
has 'E_QUERY_SOURCE' error
has 'main.vva:1:28, then ask again' error
lacks 'next: ' error

# A stored index answers a missed guess with the same names.
begin stored-guess
"$compiler" build main.vva --source-dir "$good" --no-library "${stored[@]}" --index -o "$fixture/image" > "$fixture/build" \
    || fail 'the good program was not built'
snapshot=$(sed -n 's/^VALVALIA_SNAPSHOT \([0-9a-f]*\) .*/\1/p' "$fixture/build")
[[ ${#snapshot} == 64 ]] || fail 'no snapshot was published'
refused E_QUERY_ID "${plain[@]}" "${stored[@]}" --snapshot "$snapshot" --kind neighborhood --id Ledger::total
has 'declarations named "total": "value@ledger::total"' error
has "--snapshot $snapshot" error
follow
grep -Fq 'validation=authenticated-producing-compiler' "$fixture/next.out" || fail 'the next command left the stored index'
ask "${plain[@]}" "${stored[@]}" --kind find --id later
has $'"value@ledger::later"\tlevel=source-claim\tfact=signature'
refused E_QUERY_ID "${plain[@]}" "${stored[@]}" --kind file-outline --id src/ledger.vva
has 'indexed files named "ledger": "ledger.vva"' error
follow

begin pin-without-store
refused E_QUERY_STORE "${plain[@]}" --snapshot "$snapshot" --kind files
follow
grep -Fq 'selection=live' "$fixture/next.out" || fail 'the next command did not read the source'

begin half-store
refused E_QUERY_STORE "${plain[@]}" --store "$fixture/store" --kind files
follow

# The library that the compiler carries: a missing method refuses the program, and the
# place to add it is found by name.
begin library-find
mkdir -p "$fixture/waiting"
cat > "$fixture/waiting/main.vva" <<'SOURCE'
use std::collections::VecDeque;
pub fn main() -> usize {
    let mut waiting: VecDeque<usize> = VecDeque::new();
    waiting.push_back(3);
    waiting.keep_only_what_no_library_has(|packets| *packets > 1);
    waiting.len()
}
SOURCE
library=(main.vva --source-dir "$fixture/waiting")
prime "${library[@]}"
ask "${library[@]}" --kind find --id VecDeque
has 'current-check=refused'
has 'keep_only_what_no_library_has'
has $'"type@std::vec_deque::VecDeque"\tlevel=source-claim\tfact=signature'
has 'vec_deque.vva" start='
refused E_QUERY_ID "${library[@]}" --kind file-outline --id '$std/collections/vec_deque.vva'
has "indexed files named \"vec_deque\": \"\$std/vec_deque.vva\"" error
follow
has '"library/vec_deque.vva"' next.out
has 'std::vec_deque::VecDeque<T> as std::iter::IntoIterator>' next.out
# Iterator impls sort before the inherent impl and can fill the first page.
ask "${library[@]}" --kind file-outline --id '$std/vec_deque.vva' --limit 500 --bytes 65536
grep -Fq 'std::vec_deque::VecDeque<T>::push_back' "$fixture/out" || grep -Fq 'impl:std::vec_deque::VecDeque<T>' "$fixture/out" \
    || fail 'the library outline omitted the VecDeque impl'
refused E_QUERY_ID "${library[@]}" --kind neighborhood --id vec_deque::VecDeque
has '"type@std::vec_deque::VecDeque"' error
follow

# A type the compiler builds in has no declaration and no file. The impl blocks in which the
# library gives it methods are found under its name, from a guessed member and from a guessed file.
begin library-built-in
refused E_QUERY_ID "${library[@]}" --kind item --id 'std::vec::Vec<T>::new'
has 'none of them is under "Vec" (Vec is built into the compiler and no file declares it; the library gives it methods in impl blocks, and --kind find --id Vec lists those blocks; a method in none of them is built in too, or does not exist); next: valvalia query main.vva' error
has '--kind find --id Vec' error
follow
grep -Fq 'built-in="this type is built into the compiler and no file declares it' "$fixture/next.out" || fail 'find did not say that Vec is built in'
grep -q $'^"impl:[^"]*Vec<[^"]*"\tlevel=source-claim\tfact=item' "$fixture/next.out" || fail 'the next command listed no impl block of Vec'
refused E_QUERY_ID "${library[@]}" --kind file-outline --id '$std/vec.vva'
has 'no indexed file is named "vec" (Vec is built into the compiler and no file declares it; the library gives it methods in impl blocks, and --kind find --id Vec lists those blocks; a method in none of them is built in too, or does not exist); next: valvalia query main.vva' error
has '--kind find --id Vec' error
follow

begin library-problem-owner
ask "${library[@]}" --kind problems
has $'"value@main"\tlevel=compiler\tfact=refused'
has 'line=5 column='

[[ $cases == "$expected" ]] || fail "ran $cases cases, expected $expected"
if [[ $mode == --no-store && -e "$XDG_CACHE_HOME/valvalia" ]]; then fail 'disabled cache was written'; fi
[[ ! -e "$HOME/.cache" ]] || fail 'a query ignored XDG_CACHE_HOME'
if [[ $mode != all ]]; then
    echo "ok query-live cases=$cases; expected=$expected complete ($mode)"
    exit 0
fi
echo "ok query-live cases=$cases; expected=$expected complete (--cold)"
expected=47

# Comparing two questions with identical argv also checks command text, logical
# page counts and the live cursor. No home or cache root forces a fresh read.
catalog() {
    local reused=$1
    shift
    "$compiler" query "$@" --stats > "$fixture/out" 2> "$fixture/error" || fail "query $*"
    has "\"live_catalog_reused\":$reused" error
}
fresh_match() {
    env -u HOME -u XDG_CACHE_HOME "$compiler" query "$@" --stats > "$fixture/next.out" 2> "$fixture/next.error" || fail "fresh query $*"
    has '"live_catalog_reused":0' next.error
    cmp "$fixture/out" "$fixture/next.out" || fail "answers differ: query $*"
}

begin catalog-refused
catalog 1 "${library[@]}" --kind problems
has 'current-check=refused'
has '"check_attempts":0' error
fresh_match "${library[@]}" --kind problems

# A small explicit library exercises both roots without another full std build.
begin catalog-checked
export XDG_CACHE_HOME="$fixture/explicit-cache"
tree="$fixture/tree"
lib="$fixture/lib"
mkdir -p "$tree/side" "$lib"
printf '%s\n' 'pub fn token() -> i64 { 7 }' > "$lib/lib.vva"
printf '%s\n' 'mod side;' 'pub fn main() -> i64 { side::get() }' > "$tree/main.vva"
printf '%s\n' 'pub fn get() -> i64 { 1 }' 'pub fn text() -> usize { include_str!("note").len() }' > "$tree/side.vva"
printf 'alpha' > "$tree/note"
project=(main.vva --source-dir "$tree" --library-dir "$lib")
outline=("${project[@]}" --kind file-outline --id side.vva --limit 1)
catalog 0 "${outline[@]}"
has 'current-check=passed'
cursor=$(sed -n 's/.*\tcursor=\([0-9a-f]*\) .*/\1/p' "$fixture/out")
[[ -n $cursor ]] || fail 'first page lacks a cursor'
catalog 1 "${outline[@]}" --cursor "$cursor"
has '"check_attempts":1' error
fresh_match "${outline[@]}" --cursor "$cursor"
catalog 1 "${project[@]}" --kind callers --id side::get
has $'level=checked-ir\tfact=callers'
fresh_match "${project[@]}" --kind callers --id side::get

# A direct check must recheck the original IR. After a same-size module
# edit the entry still matches, but hashing the compiler is wasted work.
begin catalog-check-module-edit
"$compiler" check "${project[@]}" --stats > "$fixture/out" 2> "$fixture/error" || fail 'check after query'
has '"live_check_reused":1' error
has '"live_check_probed":1' error
has '"check_attempts":1' error
has '"checked_reused":0' error
grep -Eq '"checked_rechecked":[1-9]' "$fixture/error" || fail 'no body rechecked'
cp -p "$tree/side.vva" "$fixture/original-side"
sed 's/{ 1 }/{ x }/' "$fixture/original-side" > "$tree/side.vva"
touch -r "$fixture/original-side" "$tree/side.vva"
status=0
"$compiler" check "${project[@]}" --stats > "$fixture/out" 2> "$fixture/error" || status=$?
[[ $status == 1 && ! -s "$fixture/out" ]] || fail 'changed module was not refused'
has '"live_check_reused":0' error
lacks '"live_check_probed":1' error
lacks '"live_catalog_open_ms"' error
sed '/^VALVALIA_STATS /d' "$fixture/error" > "$fixture/refusal"
status=0
"$compiler" check "${project[@]}" --no-store > "$fixture/next.out" 2> "$fixture/next.error" || status=$?
[[ $status == 1 && ! -s "$fixture/next.out" ]] || fail 'fresh check of changed module'
cmp "$fixture/refusal" "$fixture/next.error" || fail 'module edit changed the diagnostic'
mv "$fixture/original-side" "$tree/side.vva"

begin catalog-private
(
    umask 000
    mkdir -m 751 "$fixture/existing"
    export XDG_CACHE_HOME="$fixture/existing/fresh/nested"
    catalog 0 "${outline[@]}"
    catalog 1 "${outline[@]}"
    fresh_match "${outline[@]}"
    [[ $(stat -c %a "$fixture/existing") == 751 ]] || fail 'an existing directory changed mode'
    for directory in "$fixture/existing/fresh" "$XDG_CACHE_HOME" "$XDG_CACHE_HOME/valvalia" "$XDG_CACHE_HOME/valvalia/live-query"; do
        [[ $(stat -c %a "$directory") == 700 ]] || fail "nonprivate directory $directory"
    done
    for file in "$XDG_CACHE_HOME"/valvalia/live-query.key "$XDG_CACHE_HOME"/valvalia/live-query/{live-catalog,semantic-container-v3}-*; do
        [[ $(stat -c %a "$file") == 600 ]] || fail "nonprivate file $file"
    done
)

begin catalog-no-home
catalog 1 "${outline[@]}"
cp "$fixture/out" "$fixture/with-home"
(
    unset HOME XDG_CACHE_HOME
    catalog 0 "${outline[@]}"
    catalog 0 "${outline[@]}"
)
cmp "$fixture/out" "$fixture/with-home" || fail 'missing home changed the answer'

begin catalog-relative
(
    umask 000
    cd "$fixture"
    export HOME="$fixture/other-home" XDG_CACHE_HOME=relative
    mkdir -m 700 "$HOME"
    catalog 0 "${outline[@]}"
    [[ ! -e relative ]] || fail 'relative cache root was used'
    [[ $(stat -c %a "$HOME/.cache") == 700 ]] || fail 'nonprivate default directory'
    unset XDG_CACHE_HOME
    catalog 1 "${outline[@]}"
    fresh_match "${outline[@]}"
)

begin catalog-damage
pages=("$XDG_CACHE_HOME"/valvalia/live-query/semantic-container-v3-*)
[[ ${#pages[@]} == 1 && -f ${pages[0]} ]] || fail 'expected one container'
# Damage only the root page, leaving the authenticated manifest and length intact.
printf '\377' | dd of="${pages[0]}" conv=notrunc bs=1 seek=$(($(stat -c %s "${pages[0]}") - 1)) status=none
catalog 0 "${outline[@]}"
fresh_match "${outline[@]}"
catalog 1 "${outline[@]}"
plans=("$XDG_CACHE_HOME"/valvalia/live-query/live-catalog-*)
[[ ${#plans[@]} == 1 && -f ${plans[0]} ]] || fail 'expected one input plan'
: > "${plans[0]}"
catalog 0 "${outline[@]}"
fresh_match "${outline[@]}"

begin catalog-foreign
# Valid bytes from another cache with identical paths and producer still
# belong to a different owner. Replace the plan without transferring its key.
XDG_CACHE_HOME="$fixture/other" catalog 0 "${outline[@]}"
cp "$fixture/other"/valvalia/live-query/live-catalog-* "${plans[0]}"
catalog 0 "${outline[@]}"
fresh_match "${outline[@]}"
catalog 1 "${outline[@]}"

begin catalog-producer
# Change the exact bytes of the executing ELF without changing its code.
cp "$compiler" "$fixture/another-producer"
chmod u+wx "$fixture/another-producer"
printf 'producer variant\n' >> "$fixture/another-producer"
compiler="$fixture/another-producer" catalog 0 "${outline[@]}"
fresh_match "${outline[@]}"
compiler="$fixture/another-producer" catalog 1 "${outline[@]}"
fresh_match "${outline[@]}"
catalog 1 "${outline[@]}"

begin catalog-concurrent
# Race two cold questions on the same tree. A writer losing the lock
# still has to return its whole answer, without interleaved diagnostics.
mkdir "$fixture/together"
XDG_CACHE_HOME="$fixture/together" "$compiler" query "${outline[@]}" > "$fixture/first" 2> "$fixture/first.err" &
one=$!
XDG_CACHE_HOME="$fixture/together" "$compiler" query "${project[@]}" --kind callers --id side::get > "$fixture/second" 2> "$fixture/second.err" &
two=$!
status=0
wait "$one" || status=$?
wait "$two" || status=$?
[[ $status == 0 && ! -s "$fixture/first.err" && ! -s "$fixture/second.err" ]] || fail 'concurrent queries failed'
HOME= XDG_CACHE_HOME= ask "${outline[@]}"
cmp "$fixture/first" "$fixture/out" || fail 'concurrent outline differs'
HOME= XDG_CACHE_HOME= ask "${project[@]}" --kind callers --id side::get
cmp "$fixture/second" "$fixture/out" || fail 'concurrent callers differ'
XDG_CACHE_HOME="$fixture/together" catalog 1 "${outline[@]}"

begin catalog-options
XDG_CACHE_HOME="$fixture/disabled" catalog 0 "${outline[@]}" --no-store
XDG_CACHE_HOME="$fixture/disabled" catalog 0 "${outline[@]}" --store-bytes 0
[[ ! -e "$fixture/disabled" ]] || fail 'disabled cache was created'
: > "$fixture/unavailable"
XDG_CACHE_HOME="$fixture/unavailable" catalog 0 "${outline[@]}"
fresh_match "${outline[@]}"
XDG_CACHE_HOME="$fixture/tiny" catalog 0 "${outline[@]}" --store-bytes 1
fresh_match "${outline[@]}" --store-bytes 1
catalog 0 "${outline[@]}" --debug-assertions off
catalog 1 "${outline[@]}"

begin catalog-content
# Preserve size and mtime for an include, a module, a library and the entry.
for file in "$tree/note" "$tree/side.vva" "$lib/lib.vva" "$tree/main.vva"; do
    cp -p "$file" "$fixture/before"
    case "$file" in
        "$tree/note") printf 'bravo' > "$file" ;;
        "$tree/side.vva") sed -i 's/{ 1 }/{ 2 }/' "$file" ;;
        "$lib/lib.vva") sed -i 's/{ 7 }/{ 8 }/' "$file" ;;
        "$tree/main.vva") sed -i 's/side::get()/side::get( )/;s/ { / {/' "$file" ;;
    esac
    touch -r "$fixture/before" "$file"
    [[ $(stat -c %s "$fixture/before") == "$(stat -c %s "$file")" ]] || fail 'fixture size changed'
    catalog 0 "${outline[@]}"
    fresh_match "${outline[@]}"
done

begin catalog-absence
cp "$tree/side.vva" "$tree/side/mod.vva"
catalog 0 "${project[@]}" --kind problems
has 'E_MODULE_AMBIGUOUS'
has 'indexed=library-only'
catalog 1 "${project[@]}" --kind problems
fresh_match "${project[@]}" --kind problems
rm "$tree/side/mod.vva"
catalog 0 "${project[@]}" --kind problems
has 'current-check=passed'
fresh_match "${project[@]}" --kind problems

# A directory that does not exist is refused as without the cache, with what to correct.
begin catalog-no-directory
no_directory() {
    local status=0
    "$compiler" query "$@" --kind files > "$fixture/out" 2> "$fixture/error" || status=$?
    [[ $status == 1 && ! -s "$fixture/out" ]] || fail "a missing directory was answered: query $*"
    has 'E_QUERY_SOURCE' error
    has 'fix: ' error
    status=0
    "$compiler" query "$@" --kind files --no-store > "$fixture/next.out" 2> "$fixture/next.error" || status=$?
    [[ $status == 1 && ! -s "$fixture/next.out" ]] || fail "a missing directory was answered: query $* --no-store"
    cmp "$fixture/error" "$fixture/next.error" || fail "refusals differ: query $*"
}
no_directory "$fixture/nowhere/main.vva" --library-dir "$lib"
no_directory main.vva --source-dir "$fixture/nowhere" --library-dir "$lib"
no_directory main.vva --source-dir "$tree" --library-dir "$fixture/nowhere"

[[ $cases == "$expected" ]] || { echo "query-live ran $cases cases, expected $expected" >&2; exit 1; }
echo "ok query-live cases=$cases; expected=$expected complete"
