# Plural Check

Run from the repository root with `VALVALIA_COMPILER` set to the compiler beside its library.

```sh
p=examples/programs/pluralcheck
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native --grant input --grant out < "$p/fixtures/keys.txt"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
```

Send LF lines. A request starts with `keys M`, where M is the inclusive maximum count
(0 to 1000000000). A lone `@` starts the source catalog. Each `@ID` starts a
translation. Each message is a key, one tab and printable ASCII text.
End each request and reply with a dot alone on a line. Keys and locale IDs are
case-sensitive ASCII letters, 1 to 32 bytes. The output lists missing and extra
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
pair. It tabulates each template once per count. The 2000000 budget covers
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

The harness runs the twelve files in `ownership/` under `valvalia test` on
the selected engine with one job. Each refused mistake has a working twin.
Rust reads the same cases with a unit entry and an adapter using scoped
threads for the two task cases. It checks the expected error class and
executes every good twin. The adapter consumes its answer once, without
modeling valvalia's obligation to retrieve every answer.
