# Run Routes

From the repository root, select a built valvalia compiler. The demo starts
a private archive and Cache Log, reports cache hits, publishes through
build 10, restarts the archive and prints the replay and rebuilt index.
It needs Python 3, Git with the pinned writer commit, tar and Linux loopback.

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
D=examples/programs/runroutes
nice -n 19 ionice -c 3 python3 -B "$D/demo.py" native
```

To keep the service available to local clients, use the same variables.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --engine native \
  --grant output --grant root="$D/fixture" --grant listener=127.0.0.1:0 \
  --grant clock --grant ready --grant stop --grant scratch --grant threads=2
```

Use the printed port for HTTP/1.1 GET or HEAD on `/runs` and `/runs/r7`.
Send SIGTERM to the printed stop-target to drain the service.
The cumulative checks start and stop private instances themselves. Use a
stage number from 1 to 39 for snapshots, routing, comparison, publication,
events, cache checks, change exports and three-way comparison. Stages 13–25 add replay,
publication recovery, conditional transfers and subscriber pressure. The runner
uses a 20-second I/O timeout and a 120-second IR emission timeout. These
are local test limits. Use `--stage N` for one checkpoint plus three
route cases (ordinary capture, UTF-8 basename and empty segment).
Checkpoint 26 checks inventory and the missing-case control.

```sh
nice -n 19 ionice -c 3 python3 -B "$D/check.py" interpreter --through 39
nice -n 19 ionice -c 3 python3 -B "$D/check.py" native --through 39
```

## Snapshot

The root grant is a ReadDirectory. Keep the input stable throughout startup.
`catalog.tsv` consists of UTF-8 lines terminated by LF. Each line contains tab-separated
ID, project, sequence, result and zero to 16 further fields of the form `basename:size`.
IDs and projects are 1–32 ASCII letters, digits, underscores or hyphens. The ID
`latest` is reserved. Sequences and sizes are unsigned decimal usize without leading
zeros except zero itself. Results are `success` or `failure`. Names additionally
permit dots and non-ASCII characters and are 1–96 UTF-8 bytes, excluding . and ..
as whole names. IDs are unique and each run's basenames are unique.

The file for each name is `ID/basename` under the grant. The manifest and declared
files together can occupy at most 256 KiB across up to 64 runs. The loader reads one
regular descriptor per file, verifies exact artifact lengths and checks each mtime
before and after reading. This assumes stable input and cannot detect a concurrent
writer restoring mtime. Ordinary requests read the owned snapshot. Catalog errors
print a row and operation instead of publishing a port. The runtime acquires the
listener grant at entry, before application validation.

Run records list artifacts by ascending name with byte sizes. Runs are ordered by
ascending sequence and then ID. The engine owns HTTP framing and deadlines. Idle,
request, write and shutdown limits are 30, 15, 15 and 3 seconds.

## Routes

GET and HEAD accept the following paths. The HTTP parser decodes once. The
application checks the number of raw and decoded separators and refuses
encoded slashes. Empty segments do not match.

| Path | Result |
| --- | --- |
| `/runs` | Ordered records and continuation |
| `/runs/latest` | Greatest successful (sequence, ID), or 404 |
| `/runs/{id}` | One record |
| `/runs/{id}/artifacts/{name}` | Opaque bytes, including empty or non-UTF-8 data |

Route compilation accepts at most eight segments and rejects repeated
parameter names or a duplicate shape within one method. Parameter names
do not distinguish shapes. Among complete matches the first differing
segment favors a literal. A dead-end literal prefix loses to a complete
variable path. For example, `/runs/latest/artifacts/log` matches the
artifact route, then returns 404 because no run may have that ID.

The additional `scratch` grant is TemporaryFiles. The embedded HTTP
server's binary body needs a ReadBuffer, and its public constructor
accepts a File. For each binary response the service writes only the
selected snapshot bytes to fresh anonymous storage, rewinds and converts
it. The descriptor drops before sending. There is no scratch pathname or
write access to the archive. A conversion error returns 500.

The checker compiles a four-pattern probe, compares all 24 declaration
orders to a flat matcher, runs a pure method and checks the corresponding
trait-mediated output write for E_AUTHORITY. It builds a scratch copy
with first-registration wins and requires exactly the wrong latest reply
alongside a correct detail reply. Intermediate IR is reused under
`target/runroutes` by compiler, entry and source contents.

## Filtering and comparison

`GET /runs?project=core&result=success&limit=1` combines exact project
and result matches. `limit` defaults to 32 and accepts 1 through 32.
Pass the returned `next` as `after` with the same filters.
The key must exist in the filtered snapshot. The next page starts after
that record, including any remaining ties. A null next means no rows
remain. Alternatively `offset` skips zero through the number of matching
rows inclusive. Combining both starting positions returns 400.

`POST /compare` takes a body such as `left=r7&right=r8` (76 bytes maximum).
The names in the sorted union have before and after byte sizes or null for
absence. The change is added, removed, unchanged or modified. Only modified
files have a non-null first differing offset, zero-based. A strict prefix
differs at its length. A valid unknown ID returns 404.

Queries (512 bytes maximum) and POST bodies consist of key=value
pairs separated by ampersands. Split before percent decoding, with no plus
substitution. Duplicate or unknown keys, malformed escapes, invalid IDs
and invalid numbers return 400. See consistent reading for generation
queries. Only `/compare`, `/triple` and `/batch` accept bodies. Preflight
rejects oversized declared lengths before waiting for bytes and closes
the connection.

## Batch and method handling

`POST /batch` accepts `ids=r8,absent,r7&budget=1024` in up to 512 bytes.
Give 1–16 distinct IDs separated by commas. Each item in `items` has an
`id` and the corresponding `run` or null, in request order. The optional
`budget` is 1–4096 UTF-8 bytes, default 4096. It includes all JSON
punctuation. An answer that would exceed the budget returns 400 without
a partial result.

For a recognized method on the wrong path, the application returns 405
with the complete matching methods in Allow, or 404 for an unknown path.
GET and HEAD have identical representation lengths. The custom 405 headers
omit the engine's elapsed counter. Date and Content-Length remain engine
owned. The supported local subset uses HTTP/1.1, origin form, Host and
Content-Length. In addition to GET, HEAD and POST, the handler admits
PUT, DELETE, PATCH, OPTIONS, TRACE and CONNECT to produce route-specific
method errors. Other method tokens fail at the shared parser with its
global method list. There is no public listener in the demo or tests.

## Source paths

- [Catalog loading](catalog.vva) converts [descriptor errors](snapshot.vva)
  with `From` and `?`, preserving operation, manifest row, path and errno.
- [Route compilation](routes.vva) and [admission](admission.vva) lend a
  descriptor and request slices under separate lifetimes. The
  [probe](route_probe.vva) consumes the descriptor after dropping the
  request. [Capture parsing](capture.vva) uses the implementations in
  [parameters.vva](parameters.vva).
- [Filtering](predicates.vva) stores an owned closure in a record.
  [Pagination](pagination.vva) groups borrowed rows and skips into each
  group without copying artifacts.
- [Dispatch](dispatch.vva) returns owned answers under an empty authority
  ceiling. The [HTTP adapter](service.vva) handles effectful binary
  conversion. [The authority control](authority_probe.vva) checks that
  the ceiling follows a trait call to its helper.

## Publication

A flat root starts at generation zero. For live builds atomically replace
`CURRENT` with a positive canonical decimal usize and LF. It names the
immutable directory `gN` under the same read grant. Its `generation` file
must contain those exact bytes. It also contains the catalog and run trees
above. Never reuse a number for other content, even after restarting.
Read the active number with GET or HEAD `/generation`.

Send an empty POST to `/refresh` to load and publish a strictly newer build.
Alternatively POST `/prepare`, then POST `/commit`. Preparation replaces
any pending candidate. Commit consumes it and checks CURRENT again before
publication. Each returns JSON with the generation number or 400 on failure.
Old bytes stay available on failure. The second selector read is the decision
point. A later replacement needs another refresh. Loading is synchronous.
Use trusted local publishers and clients only. There is no authentication.

## Consistent reading

The current view and its predecessor each have a 256 KiB input budget
(512 KiB published, plus up to two 256 KiB candidates, excluding allocation overhead
and owned replies). The next publication evicts the older one. On live
roots the `after` value is `generation.project.result.sequence.id` with
an empty component for each absent filter. Repeat both filter selections
exactly. The service checks the parsed values and requires that the key
occur in that filtered view. Tokens are public positions, without signatures.
An invalid position or filter mismatch gives 400. An expired view gives 404.
The original flat root uses `sequence.id`.

Pin POST `/compare`, POST `/batch`, a run or an artifact with the single
query parameter `generation=N`. Unpinned requests choose the current view
when their complete body arrives. A response owns its bytes through delivery.

## Build feed

GET `/events` sends a close-delimited event stream. Without a cursor it
reports the current build. Send `Last-Event-ID: N` to replay later builds.
Each event has the generation as ID and JSON fields `generation` and
`runs` (the count). A current cursor gets a comment. The server retains
eight consecutive build summaries and sends a `reset` event with the latest
summary if it cannot resume. On reset, read the archive again.

A refresh spanning exactly two generation numbers also validates the
intermediate directory and publishes both in order if complete. Publishers
must reserve intervening directories for committed immutable builds.
Missing or invalid intermediates and larger jumps break history. A single
refresh can thus evict the old view. Summaries can outlive view data.
Notification checks run every 25 ms. They do no filesystem polling.

## Cache protocol

The ordinary entry still takes only its archive grants. Stage 8 runs
`client_probe.vva` with `--grant peer=127.0.0.1:PORT --grant clock
--grant ready --grant output` against a scripted peer supplied by
[check_client.py](check_client.py). The destination comes solely from
the Connector grant.

[resp.vva](resp.vva) sends one GET or SET per connection, with UTF-8
keys of 1–64 bytes and binary values of 0–4096 bytes. It accepts a null
bulk, a canonical decimal bulk with exact CRLF terminators or SET's
`+OK`. It rejects malformed or oversized frames. Each step attempts
one connect, one write or one read of at most 512 bytes. The runtime's
nonblocking connect may wait up to 100 ms within the fixed overall
monotonic deadline (one second in the probe). No read or write extends
that deadline. The probe waits for readiness between steps.

## Optional Cache Log

Use a private, empty store and a separate local Cache Log writer per archive.
The integration test uses Git to export only the writer source, LICENSE and
NOTICE at `d11c4e245c7a12caa549cf6f5074abf4c3cdbfc5` under its own
temporary directory. The writer runs with `--grant listener=127.0.0.1:0
--grant clock --grant ready --grant out --grant store=PATH`. Supply its
printed port at startup. Keep the endpoint and files private.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --entry cached --engine native \
  --grant output --grant root="$ROOT" --grant listener=127.0.0.1:0 \
  --grant clock --grant ready --grant stop --grant scratch --grant threads=2 \
  --grant timer --grant peer="127.0.0.1:$PORT"
```

Set ROOT to the live archive and PORT to the writer port. Artifact GETs
use keys `N/ID/basename` with canonical decimal generation N. Neither
name may contain a slash. Skip generation zero, previous views, HEAD,
keys over 64 UTF-8 bytes and objects over 4096 bytes. Cache Log holds
32 keys. A full table, bad response or unreachable writer leaves the owned
snapshot available.

A request schedules an asynchronous GET. A miss causes SET followed by
a verifying GET. The three operations share an eight-second deadline.
A single verified response can serve the next matching request. Check
both its identity and every byte against the selected object. Discard
mismatches without overwriting the remote value. A refresh cancels old
jobs and discards verified bytes. A SET already sent can still complete
under its old immutable key.

GET `/cache` reports pending operations, verified remote hits, misses,
acknowledged fills, responses served from verified bytes, conflicts,
failures, bypasses and cancellations. The ordinary entry returns 404.
The [cache integration test](check_cache.py) forwards raw frames, inspects both writer
keys independently and repeats with generation omitted in a scratch copy.

### Failure and recovery

Keep up to three pending jobs. A duplicate key shares its existing work.
Other requests at capacity immediately use their snapshots. One job takes
one step per 25 ms event tick in round-robin order. Waiting for a peer to read or
write never blocks an HTTP request. Establishing a connection may delay
one turn by up to the connect allowance. A disconnected HTTP client leaves
at most the bounded cache work for a later request. Refresh and Stop close
outstanding cache sockets. Restart the writer on the granted port with
its original store to replay the journal. No service restart is required.

Stage 10 holds replies behind a transparent loopback relay during a
publication, closes the writer and starts another writer on its journal.
The unchanged Connector points to the relay throughout. Checks cover
the pending cap, bypasses, old replies, readiness of another HTTP
connection, preflight, HEAD followed by GET, binary data, exact key and
value limits, and shutdown with an outstanding read.

## Change exports

Use GET or HEAD on `/changes?from=1&to=2&budget=256`. The [export](changes.vva)
compares two retained views in ascending ID order. Optional project and
result filters apply independently to each side. Removing or adding a
match yields `removed` or `added`.
A change in sequence, result, project, file set or any file byte yields
`modified`. Each page includes the longest prefix that fits the required
1–4096 byte JSON budget including its continuation or a final null.
A budget too small for progress gives 400. Repeat the request with
`&after=FROM.TO.PROJECT.RESULT.ID` from `next`. The budget may change.
The named ID must be a changed row and both views must still be retained.

## Three-way comparison

For a [three-way comparison](triple.vva), POST `/triple` with
`base=r6&left=r7&right=r8` (114 bytes maximum).
Use `?generation=N` for a retained view. The sorted union contains at
most 48 artifacts. Each item contains three byte lengths with null for
absence. Compared with the base, changes are `unchanged`, `left`, `right`,
`both` for identical edits on both sides, and `conflict` for different
edits. Equality compares all bytes and distinguishes empty from absent.

The two base comparisons run in concrete, host-free `par` arms. Tests
give Threads widths 1 and 2 and compare both answers with a direct
three-value Python model. The width grants scheduling permission.
These checks do not measure concurrent execution.

## Rollover and capacity

With builds 1 through 10, a subscriber at 3 can replay 4 through 10.
A subscriber at 2 must reset to 10. Only 9 and 10 are readable views.
An exact SET refusal `-ERR full` adds one bypass, retires the pending
job and leaves existing keys readable. No eviction or automatic retry.
The [rollover check](check_feed.py) compares the ordinary and cached
entries, including the 32nd accepted and 33rd attempted insertion.

## Restoring cursors

An optional trusted `HISTORY` at the archive root holds one to eight
consecutive `generation count` lines in ascending order, each terminated
by LF. Both fields are positive canonical decimals. Limit 256 bytes.
The [same cursor check](replay.vva) validates continuity on load and
classifies live requests. A gap, invalid file or disagreement with the
active number or count discards the history. Startup still serves the
current build. No previous object view is restored.

## Event pages

GET or HEAD `/history?after=3&budget=1024` returns an array named
`events` and a numeric `cursor`. Each event carries the same generation
and run count as the stream, plus ordered `records` or null after view
eviction. Supply the returned cursor to continue. A current cursor
returns an empty array. A position requiring reset returns 404.
The 1–262144 byte budget includes all UTF-8 JSON bytes. Malformed
queries and budgets too small for any complete answer return 400.

Add `&projects=core,tools` to select builds containing at least one
listed project. Supply one to eight distinct project tokens. The page
contains whole matching builds. The cursor advances through skipped
builds, even with no deliveries. To reconsider them after changing a
filter, replay from the earlier cursor. A summary restored without
project membership causes a filtered request spanning it to return 404.

## Staged comparisons

With a previous view and a prepared candidate, GET or HEAD `/review`
compares previous to current, then current to the selected candidate.
Otherwise return 404. This intentionally exposes staged path metadata
to local readers before commit. Each comparison lists changed
`ID/basename` paths in byte order with addition, removal or modification
and the first differing byte for modifications. Empty files participate.
The two [independent calls](review.vva) share immutable inputs and
return owned strings in source order. No worker messaging is required.

## Durable publication

Prepare and sync immutable `gN` files, their directories and the parent
before publication. Grant the [publisher](publisher.vva) read and write
access to the same private live root. Pass the expected parent and the
new number. With generation 2 active and generation 3 prepared, run

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --entry publish --engine native \
  --grant root="$ROOT" --grant state="$ROOT" --grant args --grant input --grant output -- 2 3
```

It validates the target, writes and syncs `.pending`, renames it to
`PROJECTS`, syncs the directory, then repeats for `HISTORY` and `CURRENT`. A gap
starts a new history. The successful selector rename makes the new
build visible. Check stdout for `published N` before relying on success.
The publisher also returns normally on a reported error. A failed sync leaves the outcome uncertain. Reopen the
root before deciding whether to publish again. A private test argument
`step` requires a plus byte on stdin after each reported operation.

Assume stable, unique generation identities, trusted files, atomic
same-directory rename and storage honoring file and directory sync.
On restart the selected generation must agree with the final summary.
A newer journal alongside the old selector forces a reset for older
subscribers. [Tests](check_publish.py) kill the process at eight barriers
and separately restore three possible durable states under a loss model.
These checks simulate no device failures or physical power loss.

Writers take an exclusive advisory lock on the permanent
`.publish.lock` before opening the archive and hold it through the final
directory sync. Never remove that file or mix in noncooperating writers.
A waiting writer rechecks its expected parent under the lock. A mismatch
reports `op=parent` and leaves both files unchanged. A prepared HTTP
view remains private until commit, and the prior view stays available
by number until the following publication.

## Conditional transfers

The common handler sees parsed paths but lacks Range and If-None-Match.
Use the [download entry](transfer.vva) on a live archive to retain those
fields alongside the shared framing parser.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --entry download --engine native \
  --grant root="$ROOT" --grant listener=127.0.0.1:0 --grant clock --grant ready --grant stop --grant output
```

It accepts one HTTP/1.1 request per connection, up to 8192 header
bytes and no body. It supports POST /refresh and GET or HEAD on
/generation, /history, /runs, run detail and artifacts. Strong artifact
ETags quote the generation, run ID and lowercase hex UTF-8 basename,
separated by slashes. Never reuse IDs within the same archive.
If-None-Match accepts one tag, its weak form or `*`. A match returns
304 before range selection. HEAD ignores Range. By default GET accepts a single
`bytes=A-B`, `bytes=A-` or `bytes=-N` with canonical unsigned decimals.
A satisfiable range returns 206 with inclusive endpoints. An empty
intersection returns 416 with total size. Reversed endpoints, duplicate
fields and unnegotiated multiple ranges return 400. Other conditions are outside
this local subset. See [wire checks](check_download.py).

## Acknowledged streams

The download entry accepts GET `/events?subscriber=NAME` with optional
Last-Event-ID. After consuming each complete batch, POST
`/ack?subscriber=NAME&id=N` on another connection with the last ID
in that batch. The current-position comment requires no acknowledgement.
Wait for the full batch before acknowledging. Wrong IDs, premature
acknowledgements and duplicate names return 400. Use a private trusted
loopback network. Names provide no authentication.

Each of four streams holds one batch of at most eight summaries until
acknowledged. Catch up from the acknowledged cursor or reset. GET
`/drain` reports active streams, outstanding and peak batches and
resets. The loop admits eight connections and attempts at most one
write per client per turn, 64 stream or 4096 ordinary bytes. It scans
nonblocking sockets every 5 ms with a 15 s request or write limit and
60 s between complete stream writes. Stop closes every socket. Tests
stall acknowledgements across 17 updates and trickle a second stream
one byte at a time. They measure application backlog, not kernel buffers.

## Rebuilding after reset

GET or HEAD `/index?generation=N` exports the entire retained manifest
in run order with its generation. Omit the query for the current one.
Pin each artifact request to that number. If a view expires (404),
discard the partial export and begin again. [Deployment checks](check_deploy.py)
publish 19 builds, restart the Cache Log writer at 7 and the archive at
13, then compare three final local indexes and bytes with the archive.
The relay keeps one granted endpoint while the writer restarts.

## Resuming a transfer

Send the original strong ETag as If-Range with a byte range. An exact
match permits resumption. A stale or weak validator, or an unsupported
date, returns the full representation. Process If-None-Match first.
After refresh a pinned prior view can still return 206. A 404 after
eviction requires a fresh request. Never append a 200 body to a prefix.

## Cached partial writes

Use the download command with `--entry cached_download` and add
`--grant timer --grant peer="127.0.0.1:$PORT"` for the same Cache Log
writer. The name selects caching only. No speedup is measured. Verify
the whole object before slicing. An outstanding range owns its selected
bytes and headers across refresh. This entry writes at most 64 bytes
per 206 turn. GET /cache wraps normal counters in `cache`, with
`partial` for unfinished 206 writes and `overlap` for refreshes during
those writes. The check requires two such refreshes before finishing
the old response, then compares both stored objects with the archive.

## Per-stream recovery

On either download entry, GET `/drain?subscriber=NAME` reports the
last batch cursor, whether it awaits acknowledgement, the latest
generation, the action after acknowledgement (`current`, `replay` or
`reset`) and whether that batch cursor still has a view. A missing
name returns 404. A malformed query returns 400. This snapshot pins
nothing. Read a complete batch before acknowledging even if the
server already reports its cursor. The final test holds four streams
open during publication with the writer full and compares these
predictions with the actual events.

## Project membership after restart

Checkpoint 27 publishes an optional `PROJECTS` index (18,000 bytes maximum)
before the two-column journal. Its first line is a decimal rolling checksum
of the remaining LF-terminated lines, multiplying by 257 and adding each
byte modulo 2^64. Each line repeats the exact journal number and count,
followed by space-separated distinct project tokens. An empty set means
unknown. The checksum detects accidental changes under the trusted-writer
assumption. Missing, damaged or out-of-window indexes leave unfiltered
history available. A filtered page crossing unknown membership returns
404. A valid summary remains selectable even after removing its object
directory. An interruption before journal replacement can leave an index
ahead of the old window. Readers discard that index.

Checkpoint 28 joins replay to a read. Send the delivered ID both as
`Last-Event-ID: N` and as `?generation=N` on an artifact GET. A cursor
that disagrees with the chosen generation gets 409. Missing views still
give 404. The [race](check_resume.py) stops the archive after replay,
reopens the selected build and holds four requests at their final CRLF
across a selector swap. Its local peer refuses the current fill as full.
The single-change control substitutes current bytes under the old tag.

Checkpoint 29 borrows field values from the validated request text.
The [selector](ranges.vva) collects borrowed pairs and examines up to
two matching entries for each condition, ignoring ASCII case. An empty
condition or second occurrence fails before artifact lookup.

## Reconcile build events

At checkpoint 30 run the [consumer](reconcile.vva) with pairs of
archive tokens and complete build frames as arguments. Grant only
`args` and `output`. Frames are bounded to 256 bytes. Reset and current
messages require separate handling. One process keeps the latest event
for up to 16 sources. Equal versions must carry identical run counts.
A conflict, older version or full ledger leaves accepted rows intact.
The [same ledger](ledger.vva) also checks Cache Log receipts by client
and sequence. The checker exports Cache Log at
`8128fa4dc692bdbe6207865660bbb9dc401ce10e` with LICENSE and NOTICE,
copies and compares the library and runs the [adapter](peer/receipts.vva)
with that export's packet encoder. The original writer pin is unchanged.

```sh
nice -n 19 ionice -c 3 python3 -B "$D/check.py" interpreter --stage 30
nice -n 19 ionice -c 3 python3 -B "$D/check.py" native --stage 30
```

Checkpoint 31 saves a policy closure and an owned object per ranged
request. The next service turn checks the candidate against the strong
tag captured at selection. A stale client receives the complete bytes
while a second client can resume with the current validator.

Checkpoint 32 keeps a [lazy iterator](sender.vva) over the selected
object. A short write advances the current slice only by bytes accepted.
The [probe](sender_probe.vva) accepts 1021, 2 and 1 bytes before the
next 1024-byte chunk starts. It also checks an empty sender. This is
a controlled short write, with a separate loopback range check.

Checkpoint 33 converts header syntax and missing archive views into
one request error with separate 400 and 404 responses. Duplicate fields,
reversed unconditional ranges and expired pins leave the cache idle.

## Paired range plans

Checkpoint 34 runs the offline `plan` entry with `--grant threads=1`
and `--grant threads=2`. For example, use the checked fixture as follows.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --entry plan --engine native \
  --grant "root=$D/fixture" --grant output --grant args --grant threads=2 \
  -- r7 log bytes=0-2 bytes=-0
```

The output is a planning marker and two HTTP frames in argument order.
Both arms read one view and write separate slots. The Linux check samples
the native child's tasks under /proc and requires a second task during at
least one width-two plan. If both original plans finish between samples,
the checker runs up to six more overlapping plans and compares every
complete answer. No second task observed across that bound fails the check. The interpreter supplies serial reference semantics.

Checkpoint 35 seals the [selected generation and strong tag](selected.vva).
The constructor accepts retained generations only. The response helper
can consume the tag and the cache can query the number. A helper building
a pair with an unrelated tag fails the representation check even when
the fields are declared public. The seal alone does not verify file bytes.

Checkpoint 36 derives single-range Content-Length from a
[contracted function](span.vva). Reversing constant endpoints fails
the static precondition check. The dynamic call traps at the requires
clause and a length increased by one traps at the ensures clause.
Ordinary clients get 400 for reversed endpoints and a one-byte 206
for equal inclusive endpoints.

## Fetch several ranges

Checkpoint 37 enables two to four comma-separated byte ranges with
`Accept: multipart/byteranges`. Use no spaces in the list. The server
keeps request order and overlaps. It skips unsatisfiable members,
returns 416 if none remain and limits selected bytes to 8192 including
repeats. Invalid members, excess bytes or a part containing the reserved
delimiter `--rr-parts` yield 400. Each part has its own Content-Range
and binary Content-Type. A stale If-Range still returns the full object.
The client fragments requests and reads into three-byte pieces and
checks headers and payloads with Python's MIME parser.

## Delayed cache writes

Checkpoint 38 pauses a full generation 1 SET at a loopback proxy.
Two refreshes retire the view and the archive stops via SIGTERM.
After restart, the subscriber replays 2 and 3 from Last-Event-ID 1.
Only then does the proxy send the old command to Cache Log. Its value
is visible under the original key. The test also deliberately supplies
that value for generation 3. Neither request can turn it into a hit or
an acknowledgement. The cached download entry adds `abandoned_fills`
to GET /cache to count local fills discarded on refresh. A disconnected
socket does not undo a command at the writer. This is a process restart
with a controlled transport delay on a stable filesystem.

Checkpoint 39 distinguishes lookup, fill and verification with an enum.
Only a missing lookup may start a SET. An absent verification result
fails once. Cancelling verification counts as a cancelled operation,
and leaves abandoned_fills unchanged because the SET already completed.

Use the smaller resume demo to inspect a one-byte response, its pinned
continuation and a full replacement for a client with an old validator.

```sh
nice -n 19 ionice -c 3 python3 -B "$D/demo.py" native --resume
nice -n 19 ionice -c 3 python3 -B "$D/check.py" interpreter --stage 38
nice -n 19 ionice -c 3 python3 -B "$D/check.py" native --stage 39
```
