# Finished edits

See the [first run](first/README.md) for the measured shares and answers.

This manual benchmark contains 60 single-file edits. Thirty use valvalia
features and thirty exercise arithmetic, slices and ordinary data types.
Run from the repository root with Python 3.11 or later and a compiler built
with the matching library.

```sh
python3 tests/edits/run.py target/valvalia library
python3 tests/edits/run.py --prompt > target/edits.txt
python3 tests/edits/run.py target/valvalia library --answers target/answers.json
```

The first command checks every starting program, reference and wrong twin.
Give only the second command's output to a fresh model once. It includes
the instructions, starting programs and [frozen excerpts](language.txt)
from [the language reference](../../docs/language.md) at `fa1878410`.
The links in the excerpts are relative to the original page. Save its JSON object of task IDs and replacement
strings unchanged. Inspect the replacements before running them. The runner
executes source locally and provides no sandbox.

Each TOML row places the starter (empty by default) at `@` in `base`.
The old main evaluates `old` and must print `was`. The edited client runs
that body again, checks the result and then checks `probe` against `want`.
Every successful run must exit normally and print the expected decimal integer
and newline with empty stderr. Rows without `library = true` use `--no-library`.
A `form` list requires the indicated spellings after removing whitespace.

A `deny` row also runs a forbidden caller against the submitted edit.
A `fault` row replaces the first string with the second in the reference
and requires the named error or trap from the same client. For `words` the
replacement instead changes an operation around the submitted edit. The
generated test must pass first and then find a distinguishing client.
An edit counts only when all checks pass on both engines. The counts describe
these callers and written forms. They cannot establish general correctness.

A missing answer or timeout yields a partial report and a nonzero exit.
Use `--timeout SECONDS` to change the default 60 seconds per invocation.
