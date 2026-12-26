# Reusing a live query catalog

The first live question builds one catalog for the entry and the library it
actually loaded. Keep its ordered facts, independently of the question, in a
private per-user cache under `$XDG_CACHE_HOME/valvalia` (default
`$HOME/.cache/valvalia`). A user can delete it or pass `--no-store`.
Use a separate authentication domain for this scratch data. Never publish
a snapshot, a latest pointer or a build/check result from it. Keep source
text private. Queries without a library have no library cost to amortize.

Bind the compiler executable (including its embedded library), entry, mounts,
configuration, providers and input budget. Under the ordinary edit transaction
guard, re-read the recorded filesystem closure through the same roots.
Compare content digests, including modules, includes, explicit library files
and the absence of alternative module paths. Neither timestamps nor file
sizes establish freshness. A library-only answer after a failed first load
must retain the first load's reads as well as the empty entry's library
selection. Never remember an I/O failure as an absence.

Resume the producer on an exact match. Check the original valvalia IR again
in this process before reading checked facts. A refused input can supply only
its diagnostic and source records. The ordinary live query engine still
selects facts, counts logical pages, binds cursors and formats the response.
A miss, failed check, damaged page, unavailable cache or refused write must
leave the ordinary source path available.

The stored seed exposes ordinary directory creation only. For a missing
component the Linux x86-64 host adapter starts a short-lived helper using the
same ELF and process support as its socket setup. Descriptor zero holds an
open copy of the parent. The only argument is a validated basename.
`mkdirat` requests 0700 from the start. Open the result under the held
directory even when a concurrent creator won. Failure to create a component
disables reuse for this question. Existing paths require no helper.

Use the existing configurable `--store-bytes` budget and eviction policy.
Read requested pages on demand. An unrepresentable page prevents reuse,
never a live answer. Add no size, time or file-count threshold to the
source language.

Compare three separate processes in this order, with an empty cache at the
start, recording elapsed wall time, status and both byte streams.

```sh
valvalia query examples/hello.vva --kind find --id Vec
valvalia query examples/hello.vva --kind file-outline --id examples/hello.vva
valvalia query examples/hello.vva --kind problems
```

Run [the comparison](live-query-catalog.py) with the original and changed
compiler built by the same seed, using the same library and inlining flags.
The script starts with separate empty cache roots and compares both streams
and the exit status byte for byte. It measures each process through exit,
including writing cached data on the first call.

```sh
python3 bench/live-query-catalog.py target/base target/candidate
python3 bench/live-query-catalog.py --modes target/candidate
bash tools/query-live-test.sh target/candidate
bash tools/query-live-test.sh target/candidate --warm
bash tools/query-live-test.sh target/candidate --no-store
```

The separate `--modes` comparison gives each question a fresh cache. It
times the first invocation, repeats the same question with that cache, then
uses `--no-store` with the populated cache still present. It compares both
streams and exit status across all three invocations of each question.

## Devmain measurement, 2026-12-26

Compared `4fe2afefdc78851189162cfcb72ffec24dc7615a` with
`a0ef6669ca26ed699d048ef23e35b3fe29e56706` on CPU 0 with its SMT sibling
16 reserved. One ordered run per binary, each starting with an empty
application cache. There was no attempt to clear the host file cache.
Use the first generation from the same stored seed in each checkout.
The seed parses the compiler against its own embedded library. The resulting
compiler embeds the checkout's library. The two revisions have identical
library and seed bytes.

```bash
mkdir -p target
gzip -dc seed/valvalia.gz > target/seed
chmod +x target/seed
stack=()
case $(target/seed 2>&1 || true) in *--stack-bytes*) stack=(--stack-bytes 4294967296) ;; esac
target/seed build src/main.vva --runtime-source library/runtime.vva \
    --inline-limit 64 "${stack[@]}" --no-store -o target/candidate
```

Keep the baseline binary as `target/base` in the candidate checkout. Run the
comparison above from there. Times include all work through process exit.

| Question | Before, wall s | After, wall s | stdout bytes |
| --- | ---: | ---: | ---: |
| find Vec | 35.903720 | 31.618768 | 8,591 |
| file-outline examples/hello.vva | 34.438024 | 1.129117 | 765 |
| problems | 28.652040 | 1.273429 | 548 |

All three stdout streams matched byte for byte. Every stderr was empty and
all six statuses were zero. The second question met the two-second target.
These observations do not establish a cold-start improvement.

| Binary or stdout | SHA-256 |
| --- | --- |
| Before, 88,547,266 bytes | `dcde3acfc3d5242c606cb83974c97b54e6c4b8e11e99b3998586e0ea326d1128` |
| After, 88,645,780 bytes | `51f3472a0f90e953e84e514cef2ccc371c81210463aa2aaeeb573cf36c68de9e` |
| find | `0405e94709afd171253057473420ffaf657b8b442c994506b2748d9cddfcfab0` |
| file-outline | `2d613c174e0a67cb54ae9294ce7e6a39ba55aae7143cbda1f3785f38c456e757` |
| problems | `a91fbb8703ecd7f92dc73681b52eecaf72c155e1304a61f6ed86a2d817a4b846` |

Separate `--stats` runs with another empty cache reported 35.429 s in catalog
construction and 7.044 s in publication on the first question. That process
took 45.15 s with 406,396 KiB peak RSS. Both later processes reported
`live_catalog_reused=1`, one check attempt, four rechecked bodies, zero
reused checks and 13,412 KiB peak RSS each. The uncached baseline
`problems` profile used 372,432 KiB. On the second question 1.135 of
1.139 s went to opening the catalog, which includes reading the executable
to establish its identity. The first question still pays for the complete
catalog. A tree whose catalog cannot be retained still needs a published
index for repeated fast answers.

### Each question cold, warm and with reuse disabled

A separate `--modes` run on devmain used the same candidate executable
(`51f3472a` above), CPU 0 and reserved sibling 16. Each question started
with its own empty application cache. The warm and `--no-store` processes
ran with that same directory populated. Each cell is one wall time in
seconds through exit, without `--stats`.

| Question | Cold | Warm | `--no-store` |
| --- | ---: | ---: | ---: |
| find Vec | 34.987991 | 1.524241 | 38.597925 |
| file-outline examples/hello.vva | 36.657683 | 1.094871 | 28.874234 |
| problems | 30.394637 | 0.839930 | 29.223357 |

For each question the three stdout streams were byte-identical and had the
same digest as in the original comparison. All nine statuses were zero and
all stderr streams were empty. In the ordered comparison `find Vec` had to
build and save the catalog. Here its second invocation could reuse it.
Cold and disabled times varied in both directions.

## Direct checks after a live query

A successful query has already produced original valvalia IR. A direct
source check can skip loading and elaborating the same program if it
revalidates the inputs, authenticates the current producer and checks that
IR independently. A check only reads the cache. It never creates a key,
discards a damaged record or writes new state.

Reading the compiler executable to identify its producer is expensive.
Filtering only on the entry bytes cost a first prototype 4.365 s for a
check after a module edit versus 2.899 s with reuse disabled. A small
two-file regression spent 1,243 ms opening the cache out of 1,249 ms
total, even though the ordinary check had to run anyway.

Instead, look for a plan for the requested query. Use the filename and a
fixed prefix only to locate a container in the private cache. Authenticate
its manifest, length and plan with the producing compiler's identity and
the cache owner's key. Before hashing this executable, compare the regular
files under the caller's held roots, starting with the entry. Retain the
bytes and absent candidates for the ordinary loader on a miss. A mismatch
ends the attempt. Considering one authenticated history bounds the work
to one recorded closure. An older producer may cause an unnecessary miss.

Only the current executable, key, namespace and request can authorize
reading the plan's IR. Recheck the current manifest, input list and IR
digest, then run the independent checker. Refused and library-only plans
cannot answer a check. The [module case](../tools/query-live-test.sh)
requires an exact hit first. After a same-length, same-mtime module edit
it requires the ordinary refusal without opening the current store.

### Devmain results on batch 28

Build the first generation as above with base `686084de9` plus this change.
The measured binary was 89,877,001 bytes with SHA-256
`ab2b521807224b7cf59d1b7caac4f11aa33b3a3490cf9598f1c7c99223fda768`.
Run the [paired measurements](check-after-query.py) and the
[focused controls](../tools/check-after-query-test.py) from the repository root.

```sh
python3 bench/check-after-query.py target/candidate
python3 tools/check-after-query-test.py target/candidate
bash tools/query-live-test.sh target/candidate
```

The 2026-12-27 JST run on the same devmain CPU as the query trial alternated
the order of the two processes across successive pairs. Exit status, stdout
and stderr matched after removing the `--stats` record.
The table gives median elapsed seconds including process startup and exit.

| Check of a copy of `examples/hello.vva` | Pairs | Default | `--no-store` |
| --- | ---: | ---: | ---: |
| Empty cache | 1 | 1.569069 | 1.564447 |
| After a successful query | 5 | 0.865549 | 1.491292 |
| Entry edited | 3 | 1.766361 | 1.950686 |
| Entry restored | 1 | 0.882456 | 1.576589 |
| Different debug configuration | 1 | 1.501199 | 1.508930 |
| Added module edited after its query | 3 | 1.606221 | 2.365791 |

Each of the five exact hits rechecked all four bodies in one attempt.
Median peak RSS fell from 196,075,520 to 26,091,520 bytes. Opening the
catalog still took a median 863 ms. Three intervening warm queries took a
median 0.867 s and matched the initial 34.536 s query. Both edits preserved
file length and mtime. Neither edit entered the expensive probe. The module
control varied from 1.655 to 3.039 s. The absent probe shows the wasted
work was avoided. The timings alone do not establish a speedup on errors.
