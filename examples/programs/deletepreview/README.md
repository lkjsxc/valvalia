# Delete Preview

Run from the repository root with the compiler and adjacent library.

```sh
V=$VALVALIA_COMPILER
printf '%s\n' 'validate|project:A;task:B,project:cascade:A|A' |
  "$V" run examples/programs/deletepreview/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out
python3 -B examples/programs/deletepreview/check.py interpreter --through 4
python3 -B examples/programs/deletepreview/check.py native --through 4
```

Each stdin line has `validate|export|roots`. Separate rows by semicolons.
Each row starts with `table:ID` and has zero to two comma-separated
`field:rule:target` or `field:-` entries. Rules are cascade, clear and block.
IDs are globally unique. All names have one to sixteen ASCII letters, digits
or underscores and cannot start with a digit. Roots are distinct IDs separated
by commas. Empty exports and root lists are valid. Each answer ends with a dot
line. Error locations count rows and fields from one in input order. Row zero
means the request and then item numbers count roots. Zero means the whole item.

The limits are 256 rows per export, 131072 bytes per record, 2048 records,
524288 input bytes and 1048576 output bytes. Batch errors replace all answers.
Only stdin and stdout are needed. There is no database or file access.
The check uses Python 3 and Rust 2024. It writes inputs, expected answers,
the Rust executable and actual replies to `target/deletepreview/`.

Use `index` in place of `validate` to print each target and its incoming
`child.field` entries in byte order. The program checks this list against
a scan of the export, including targets with no children.

`cascade` lists all IDs reached through incoming cascade references,
including the requested roots. Empty roots reach nothing.

`reasons` lists deletions by shortest distance then ID. A row records its
ID, depth, parent ID and field. Roots use dashes. Ties choose the smallest
(parent ID, field) in byte order. `why:ID` follows those entries to a root.
