# Ledger Join

Reconcile two synthetic CSV exports offline. From the repository root, export
`VALVALIA_COMPILER` to a built valvalia executable and run the [demo](demo/left.csv)
with its [second export](demo/right.csv).

```sh
p=examples/programs/ledgerjoin
printf 'A\n' | "$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant files="$p/demo" --grant input --grant out --grant status --grant threads=1
```

The USD rows for A pair left row 2 with right row 1 at 200 cents, then left
row 1 with right row 2 as a change from 100 to 300. The last record locates
both A groups and gives their separate totals. Use `--engine native` for native
execution. Supply empty stdin to skip the last record.

## Input

The read-only directory holds regular files `left.csv` and `right.csv`. Each
allows 32,768 bytes including the header and up to 128 data records. Use UTF-8,
commas and LF or CRLF. The final terminator is optional. Enclose a field in
double quotes to keep commas or line breaks. Double a quote inside a quoted
field. Only a separator, record end or EOF can follow the closing quote.

Each header must name each column once, in any order. Every row has four fields.

| Name | Meaning |
| --- | --- |
| `reference` | Nonblank text, compared exactly |
| `currency` | Nonblank text, compared exactly, no conversion between currencies |
| `amount` | Optional ASCII sign, one or more digits, a point and two digits. Magnitude at most 10000000000000.00 |
| `note` | Arbitrary text, including empty text |

Only the blank check trims whitespace. Integer conversion checks each digit
and normalizes negative zero. Even the largest difference fits in signed
64-bit cents because 256 times 10¹⁵ is below 2⁶³.

Stdin supplies one optional UTF-8 reference of up to 32,770 bytes including
its optional final LF or CRLF. Other newlines are data. Text stays data
throughout. The program has no spreadsheet evaluator, network or writable
directory grant.

## JSON Lines

Groups sort by reference and then currency in UTF-8 order. Within a group each
left row in source order takes the first unused right row with equal cents.
These exact pairs come first. Each remaining side sorts by cents and then
source ordinal. Pair corresponding rows as changed, then emit surplus rows
one at a time.

- `["pair",reference,currency,kind,left,right]` uses `exact`, `changed`, `left`
  or `right`. Each side is `[row,line,byte,cents,note]` or `null` for absence.
  Data rows and physical lines start at 1. The record offset counts bytes
  from 0 at the start of the file. A quoted LF increments only the physical line.
- `["total",currency,exact,changed,leftOnly,rightOnly,leftCents,rightCents,difference]`
  follows in currency order. Counts refer to pair kinds. Difference is right
  minus left, including all unmatched rows.
- `["detail",reference,groups]` lists only that reference's groups. Each entry
  has currency, first and last pair line numbers (inclusive, starting at 1),
  then the same seven numbers as a total for that group. A miss gives `[]`.

On failure the program returns status 2 and emits a single
`["error",file,row,line,byte,code]`. File 1 is left, 2 right, 0 stdin.
Header and file-level errors use row 0. Syntax errors point to the offending
byte or EOF. Conversion errors point to the field start. Left errors take
precedence even if opening the right file fails.

## Checks

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/ledgerjoin/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/ledgerjoin/check.py native
```

[Header binding](header.vva) uses [field reflection](../../../docs/language.md#field-reflection)
on the [record](schema.vva) instantiated with column indices. Each reflected
name fills its own slot. [Conversion](convert.vva) instantiates the same
record with text and cents. Unescaped text borrows the input and doubled
quotes decode into owned strings. The files are read before the two `par`
arms parse them. [Grouping](groups.vva) uses a trait implemented on the row
in another module and stores borrowed keys and row positions.

[check.py](check.py) reads the same bytes with Python CSV, preserves newlines,
uses Decimal and searches explicit lists of unused ordinals. It compares all
records and checks each ordinal appears once. It exercises both widths on
the two-pair case, reorders the declaration, and isolates the header loop in
[a visibility probe](visibility.vva) that must reject a private note field
with `E_STAGE`. A scratch version sorts and pairs entire groups immediately.
The check requires the two predicted wrong changes even though both sums
and the difference still agree. The suite also checks malformed inputs,
position reporting, left precedence and both file limits.
