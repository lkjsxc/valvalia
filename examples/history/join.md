# Joining two checked history edits

The experimental `join` entry in [revision.vva](revision.vva) uses the
[same grants and gate as submit](../README.md#history-revisions-and-the-candidate-gate).
The caller stages a proposed child with `put`, then sends one line to `join`.

```text
ACTION TIP CHILD STALE EVENT
```

`TIP` is the expected current log tip. `CHILD` and `STALE` are revision IDs.
The child's only parent must be the revision at the tip. The current and
stale revisions must be distinct, each with the preceding logged revision as
its only parent. All three revisions must carry exactly one request apiece.
The child's request bytes must equal the stale request bytes.

For a new action at that tip, the history program rehashes the objects and
uses the confined compiler to [check each complete edit plan](../README.md#replaying-a-checked-revision).
The caller supplies the proposed bytes, so the compiler needs no write grant.

| Starting tree | Request | Required tree |
| --- | --- | --- |
| Previous | Current | Current |
| Previous | Stale | Stale |
| Current | Stale | Child |
| Stale | Current | Child |

All four checks compare the full file map, including untouched paths.
If the last edit is refused or its plan differs, `join-held` means the child
replays on the tip but the other order fails to produce it. On the first
three rows a refused edit gives `request-refused` and a plan mismatch gives
`not-a-replay`. Unrelated revisions get `not-siblings`. A launch error at any
step gives `gate-unavailable`. Missing objects and unsupported request counts
retain the submit refusals. Every refusal leaves a settled log and head unchanged.

Only the child runs the candidate tests. On a pass the writer rechecks the
action and tip under lock and appends just that child. The log event stores
the 64 hex digits of STALE, LF and at most 4,031 bytes of EVENT. This binds the
stale revision to retries and distinguishes a join from a single-line submit
or advance. The revision format stays unchanged. `verify` still checks the
logged parent chain and its objects. It does not reprove joins or check the
stale objects referenced by events.

## Reproduce

```sh
sh tools/history-request-test.sh --compiler target/velvalia
```

The [requests](../../tools/fixtures/history-request/requests/) rename
`a::norm` to `normalize` and reuse `norm` for a function that adds ten.
Adding `extra() { a::norm(5) }` first lets the rename rewrite the new call,
which returns 6. Adding it last gives 15. Both trees pass the original test.
The join holds. With `extra` computing `5 + 1`, the two orders give identical
files and the child passes. A commuting edit that makes the test fail still
gets `gate-failed`.

Without the replacement `norm`, adding the caller after the rename fails
because the name is gone. With the rename at the tip the caller gets
`request-refused`. With the caller at the tip the rename works, but the
reverse order fails and the join gets `join-held`.

## What the check can miss

The [explicit request](../../tools/fixtures/history-request/requests/explicit/1.json)
replaces the declaration and the two original callers individually and adds
the new `norm`. On the common parent it gives the same files and dry-run
report as the rename with reuse. It leaves the added caller alone in both
orders. Both now produce the same files, so `join` **writes a child where
`extra()` returns 15** even though the author saw 6. The original test passes.
A test requiring `extra() == 6` would catch the change.

Use `join` explicitly after reviewing the tip. It checks the files produced
by these exact requests and compiler. It cannot guarantee that a name still
refers to the same declaration. `submit` remains available for ordinary edits
and explicit resolutions.
