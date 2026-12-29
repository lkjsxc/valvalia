# Schema Gate

Run from the repository root with `VALVALIA_COMPILER` pointing to the valvalia executable beside its library and rustc on PATH.

```sh
V=$VALVALIA_COMPILER
"$V" run examples/programs/schemagate/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/schemagate/fixtures/wire.txt
python3 -B examples/programs/schemagate/check.py interpreter --through 1
python3 -B examples/programs/schemagate/check.py native --through 1
```

Send up to 256 records on stdin separated by byte 30. EOF also closes a nonempty final record. Each answer occupies one line on stdout. The first byte beyond 8192 in a record or beyond 256 terminated records ends the session with an error. Answers over 65535 bytes yield an output error.

`wire M b,a|JSON` checks and rewrites an object with keys sorted by ASCII. Use 1–6 distinct ASCII identifiers (letter or underscore, then letters, underscores or digits, at most 24 bytes). M is 0–15. Wire values in order are null, false, true, and integers 0 through M. Use plain double-quoted keys, no escapes, canonical unsigned decimal, and JSON whitespace. Wire errors count bytes from zero after the bar. Duplicate and unknown names point to the opening quote. A number exceeding M points to the first excessive digit.
