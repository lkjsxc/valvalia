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
