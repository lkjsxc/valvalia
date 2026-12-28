# First run · 28 December 2026

Gemini Neon finished **52 of 60 edits (86.7%)** on both engines.
It finished 24 of the 30 valvalia edits and 28 of the 30 ordinary edits.
Both engines rejected the same eight submissions.

| Group | Native | Interpreter | Both |
| --- | ---: | ---: | ---: |
| authority | 5/5 (100.0%) | 5/5 (100.0%) | 5/5 (100.0%) |
| contracts | 4/5 (80.0%) | 4/5 (80.0%) | 4/5 (80.0%) |
| par | 5/5 (100.0%) | 5/5 (100.0%) | 5/5 (100.0%) |
| sealed | 4/5 (80.0%) | 4/5 (80.0%) | 4/5 (80.0%) |
| suspend | 1/5 (20.0%) | 1/5 (20.0%) | 1/5 (20.0%) |
| words | 5/5 (100.0%) | 5/5 (100.0%) | 5/5 (100.0%) |
| **valvalia** | **24/30 (80.0%)** | **24/30 (80.0%)** | **24/30 (80.0%)** |
| data | 8/10 (80.0%) | 8/10 (80.0%) | 8/10 (80.0%) |
| numbers | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) |
| slices | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) |
| **ordinary** | **28/30 (93.3%)** | **28/30 (93.3%)** | **28/30 (93.3%)** |
| **all** | **52/60 (86.7%)** | **52/60 (86.7%)** | **52/60 (86.7%)** |

The compiler reported `E_TYPE` on `contracts/append`, `sealed/stack`,
`data/filter` and `data/lookup`. The first three used `Vec` without a type
argument and the last used `Option` without one. It reported `E_SUSPEND`
on `suspend/reply`, `suspend/chain`, `suspend/count` and `suspend/cancel`.
Each contained `suspend ask(, n)` where the first argument must be `_`.

## How to replay the score

The [tasks and runner](../README.md) were published in `9eb35bb0a`
before this run. From the repository root, use a compiler and library
built from `fa1878410` at the paths below.

```sh
python3 tests/edits/run.py target/bin-fa187841/valvalia target/bin-fa187841/library \
  --answers tests/edits/first/answers.json
```

Gemini Neon received one prompt in a fresh web chat. It contained all
60 starting programs, instructions and excerpts from the language reference.
The model saw no reference edits, probes or compiler feedback. The
[response](answers.json) contains all 60 replacements exactly as received.
There was no second attempt. The score includes any changes the web interface
may have made to the text. We cannot distinguish them from model errors.

Both engines passed all 60 reference edits before the model run.
For each submitted edit, each engine checks the old and new callers together.
Ten tasks also test a forbidden caller against the submission. Five run
the submitted words check against both the original and a faulty operation.
The other 45 use a fixed wrong implementation as a control. These controls
test the callers and compiler independently of the submission.

| Input | SHA-256 |
| --- | --- |
| Task files | `38a0fad7b1857cea1a84cf625252d76d11e8b6a867b3588717d6e06ffaf2b469` |
| Prompt | `b63cb72e38afaa7d5147f3f041274317793269b2f5cc8ee2df29daf853a6cfd0` |
| Answers | `ef48f065b010d1936ad821f7285c2d405ba1e10148d875d9e4fc291a52d239db` |
| Compiler | `f1af8b960cf43c742812e30bbca163dac7a5e389e1522ec4b4651fa0a447909c` |

```sh
export LC_ALL=C
sha256sum tests/edits/*.toml | sha256sum
python3 tests/edits/run.py --prompt | sha256sum
sha256sum tests/edits/first/answers.json target/bin-fa187841/valvalia
```
