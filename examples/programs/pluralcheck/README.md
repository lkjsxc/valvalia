# Plural Check

Use `check M` to find the first count where a translation loses or adds a
placeholder. In `fixtures/release.txt`, French key `Archive` omits the second
`$file` only at 61. The `explain` command there also reports the work behind
that answer. The first arm of the choice at bytes 0..39 uses `file` once.
The source uses it twice. Both sides use `folder` once.

Run from the repository root with `VALVALIA_COMPILER` set to the compiler
beside its library. The checks require Python 3, rustc and Linux procfs for
the native thread sample. They write scratch data under `target/pluralcheck`.

```sh
p=examples/programs/pluralcheck
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/keys.txt"
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
```

Send LF lines. The header gives the command, inclusive maximum count M
(0 to 1000000000) and any command arguments separated by single spaces.
A lone `@` starts the source catalog. Each `@ID` starts a
translation. Each message is a key, one tab and printable ASCII text.
End each request and reply with a dot alone on a line. Keys and locale IDs are
case-sensitive ASCII letters, 1 to 32 bytes. `keys M` lists missing and extra
keys by locale then key in byte order. Error lines name the catalog, one-based
message line and byte, and cause. Request lines count from the header.

Allow 1 to 8 translations, 64 keys per catalog, 512 template bytes per key and
32768 bytes per request excluding its final LF and terminator. A batch has at
most 2048 requests and 1 MiB of input. Reply limits are 256 KiB per request
and 8 MiB per batch. A batch framing or capacity error ends processing.

`tokens M` lists spans relative to the template (zero-based, end excluded).
A name starts with a dollar and takes all following ASCII letters. Two dollars
encode one literal dollar. A single dollar elsewhere is an error. Brackets and
vertical bars are structural tokens. The harness also compiles `model.rs` with
Rust 2021. Its input lines contain a command and two templates separated by tabs.
For `revise`, append each replacement as another tab-separated template.

`tree M` checks the grammar and lists node counts and whole-choice spans
with divisor (zero means exact) and value. Write `[=61|yes|no]` or
`[%3=1|yes|no]`. Both bars are mandatory. Arms may be empty and may nest
to depth 16. Decimal constants are 0 through 1000000000, divisors 2 through
6, residues strictly less than the divisor. No whitespace inside conditions.
Each ordinary text run, escape, name and choice counts as one node.

`at M N` evaluates every common key at N (0 through M). Append a locale and
key to select one message, for example `at 120 61 fr File`. Y selects the first
arm, N the second. Paths give choice spans, names preserve selection order,
and frequencies and differences use byte order. Words and ordering do not
affect the verdict. A second occurrence still counts.

`scan M` checks every count through M (at most 4095) and prints the first
failure with evidence or a pass per key. Missing and extra keys have separate
lines. The request budget is 2000000 candidate visits, charging each count
one plus the number of nodes on both sides, including unselected arms.

For a possible key rename, `grid M` compares all source keys with all keys in
one translation. It prints both keys and the least mismatch or `pass` for each
pair. It tabulates each distinct template text once per count across the two
catalogs. Different keys can share the same text. The 2000000 budget covers
all nodes plus (keys + pairs) times (distinct names + 1) per count.

Use `check M` for the full range. `points M` shows the tested counts and
`regrid M` uses one joint cover for the whole grid. Collect exact constants
from both trees, including nested, unselected arms. Keep every distinct one
in range, then the least remaining count for each residue modulo 60, if any.
Every other count fails all exact tests and has the same remainder as its
representative for every permitted divisor, since each divides 60. Induction
through the selected arms gives the same sequence of names. Sorting puts
the smallest witness first. There are at most 60 plus the number of distinct
in-range exact constants. The mutation check in `check.py` substitutes 0..59
in a scratch copy and requires the precise failure in `fixtures/exception.txt`
to disappear at 61 while the result through 60 stays unchanged.

`keep M` expects a single key in the source and translation and a replacement
introduced by `+ID` for the same locale and key. Each template needs a name.
Before and after lines show the first syntactic name on each side followed by
the range result. A manually implemented Clone preserves distinct borrow
origins. The old translation and its tree leave scope before the replacement
is parsed. Only the source view and owned output survive.

`batch M S B forward` divides a key's sorted candidates by position modulo
S (1 through 4). Each slot checks at most B (1 through 512) per call. Replace
`forward` with `reverse` to inspect completed replies in reverse order. A
line lists position=count followed by + for pass or - for mismatch, then
the next position, remaining work and the slot's earliest bad position.
A dash alone means none. Empty slots already have no work. Each round is
validated before advancing any slot. The final line counts checked candidates.

`first M S B forward` also accepts reverse order. A pending failure can
still be displaced. A proved failure has a passing prefix covering every
smaller representative. A pass needs complete coverage. All replies from
an already issued round are inspected, then unnecessary rounds are skipped.
With two slots and allowance two, slot zero can fail at position 2 while
slot one has yet to deliver its failure at 1. Delivery order cannot decide it.

`edit M S B forward` accepts one translation followed by up to seven whole
replacements (`+ID`). Use reverse to change delivery order. One round advances
the durable state for each common key per revision. A preview finishes on a
copy and checks a fresh scan of a newly built cover. Reuse requires the same
run, key, locale, source bytes, translation bytes and M. A changed or
reintroduced key gets the revision number as its version. Delayed batches
from earlier versions must fail even after restoring identical text.

`audit M S B forward` takes one common key. It damages one field at a time
before trying the genuine batch and replaying it. Validation covers identity,
round, slot uniqueness, assignment, positions, candidate values, completeness
and summary consistency. Workers are trusted to evaluate templates correctly.
These checks cannot prove a consistent lie about a predicate.

## Measuring scans

The harness also runs the separate `profile.vva` entry with the input and
out grants plus `--grant clock`. It takes up to 64 single-key scan/check
frames within 64 KiB. Each line gives elapsed nanoseconds, tested counts,
representative count, counts skipped, nodes visited on selected paths and
bytes of retained verdict and evidence (excluding locale and key). The
following lines contain those exact bytes. Only the scan loop and its
scratch allocation are timed, excluding compilation, parsing, candidate
generation and report formatting. The Rust witness uses the same interval
and inputs. Timing is printed only after counters and evidence agree with
Python. These are individual samples on a shared host.

## Ownership controls

The harness groups the twelve files in `ownership/` into two compilations.
It requires the error code at the expected line and byte of each mistake
and checks all six working twins against their expected values. The cases
also run individually under `valvalia test` with the same compiler flags.
Rust reads the same cases with a unit entry and an adapter using scoped
threads for the two task cases. It checks the expected error class and
executes every good twin. The adapter consumes its answer once, without
modeling valvalia's obligation to retrieve every answer.

## Scoped workers

`parallel`, `revise`, `validate` and `explain` take the arguments of
`first`, `edit`, `audit` and `summary` respectively. `summary` adds per-slot
coverage to `first`. It counts ordinary residue classes after subtracting
exact exceptions, checks that their populations sum to M+1, and distinguishes
covered counts, known differences and counts still pending at an early stop.
For example, the following job checks two lists against the same trees.

```sh
p=examples/programs/pluralcheck
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out --grant threads=2 < "$p/fixtures/release.txt"
mkdir -p target
rustc --edition=2021 -O "$p/model.rs" -o target/plural-model
printf 'parallel 120 2 4 reverse\t$file\t[=61|$item|$file]\n' | target/plural-model
```

The optional threads grant controls concurrency. The program cannot read it.
At two slots the owner calls `std::task::spawn` with two owned assignments.
Both closures finish before it returns. The owner joins the worker once,
then optionally reverses the replies. Other widths use
`std::slice::par_for_each` over private exchange records. A slot is a
position with progress that persists across calls, even if another thread
runs it. Neither worker has I/O authority. The ordinary serial path runs
the same assignments without parallel calls.

The harness emits fresh IR, checks both paired call sites, compares complete
serial and worker replies under grants 1, 2 and 4, and samples Linux tasks
(including the owner) while rerunning 48 copies of the workload natively.
Sampling spans thread starts and exits. A logical slot count is independent
of both a grant and a task-directory sample. Rust uses scoped threads and
owned tree nodes on the same positive cases.

A phase could gather each producer's position records in send order, grouped
by slot. A pool could retain each slot's next position and first bad index.
An old reply's rejection would not undo pool writes, so progress should
remain provisional until validation. The owner must still check key version,
assigned positions, counts and coverage even with pool identity and version.
Such a pool would need one shutdown. In a stream, returning None would
retire a producer for that stream, so an idle round needs an explicit empty
batch if later work is possible. The tested library provides scoped tasks.
These phase, pool and stream comparisons are design observations.
