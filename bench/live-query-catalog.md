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
bash tools/query-live-test.sh target/candidate
bash tools/query-live-test.sh target/candidate --warm
bash tools/query-live-test.sh target/candidate --no-store
```
