# Schema Gate

Schema Gate checks a finite JSON release contract. For each operation it answers whether an old client can use a new server and a new client can use an old server. Each break names a concrete request or response, followed by every reason it would be rejected. An optional field becoming required can break old requests and new clients reading old responses.

Run from the repository root with `VALVALIA_COMPILER` pointing to the valvalia executable beside its library and rustc on PATH.

```sh
V=$VALVALIA_COMPILER
"$V" run examples/programs/schemagate/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out --grant threads=2 < examples/programs/schemagate/fixtures/rolling.txt
python3 -B examples/programs/schemagate/check.py interpreter --through 13
python3 -B examples/programs/schemagate/check.py native --through 13
```

The driver uses standard input, standard output and an optional thread grant. All I/O stays with the caller. Use a grant of one to keep the same program serial. To run the separate Rust witness from the root, use

```sh
mkdir -p target
rustc -O --edition=2021 examples/programs/schemagate/witness.rs -o target/schema-rust
target/schema-rust < examples/programs/schemagate/fixtures/rolling.txt
target/schema-rust speed
```

## Records

Send up to 256 records on stdin separated by byte 30. EOF also closes a nonempty final record. Each answer occupies one line on stdout. The first byte beyond 8192 in a record or beyond 256 terminated records ends the session with an error. Answers over 65535 bytes yield an output error.

`wire M b,a|JSON` checks and rewrites an object with keys sorted by ASCII. Use 1–6 distinct ASCII identifiers (letter or underscore, then letters, underscores or digits, at most 24 bytes). M is 0–15. Wire values in order are null, false, true, and integers 0 through M. Use plain double-quoted keys, no escapes, canonical unsigned decimal, and JSON whitespace. Wire errors count bytes from zero after the bar. Duplicate and unknown names point to the opening quote. A number exceeding M points to the first excessive digit.

`versions 2 b,a|get;- a!=0;+;- a?=null/int;+|put;-;-;-;-` describes up to eight unique operations, sorted by name. Each operation gives old request, old response, new request and new response. Start each schema with `+` for open or `-` for closed. Separate clauses by single spaces. A field uses `!=` for required or `?=` for optional. Join values, kinds (null, bool, int) and inclusive ranges like `0..1` with `/`. The normalized decimal mask uses bits 1, 2, 3 and 4+n for null, false, true and n.

`read 0 id|- id!=null/0|{"id":null}` shows the reads (a dash means absent), then all errors or `ok`. Missing required keys come before wrong values, then forbidden names. Each group follows ASCII key order.

`>a,b` requires b when a occurs. `~a,b` disallows both together. Both endpoints must be distinct listed keys. Presence includes null. Rules inspect the same message and errors follow rule order, even in cycles.

`least 0 a 7|- a!=0` finds the first message or reports `empty`. The order compares field counts then the sorted list of (key, value) pairs. The last argument limits each search to 0–100000 units. A visited presence set and a tested assignment each cost one unit. Running out before finishing a level gives `error budget`, including when a provisional answer exists.

`compare 0 id 100|- id!=null/0|- id!=0` checks inclusion from left to right. A break includes the smallest witness and every receiver error, recomputed with the recording reader. `included empty` means the sender has no messages.

`roll 0 id 100|get;- id!=null/0;-;- id!=0;-` checks the old client (old requests to new, new responses to old), then the new client in reverse. Each direction has its own budget. Add `--mutation` to either check command to require the same oracle to detect the loss of the sole null witness in a scratch build.

Replace `compare` by `reduced` to use the search behind `roll`, or by `both` to check agreement. The full search uses every value. Both visit presence sets by size, count each visited set, try assignments in pair order within a set and compare its first hit against hits from every other set of that size. Only then can the level end. The reduced search skips assignments for sets that violate the sender's required keys, closed flag, implications or exclusions. For each present key it retains the earliest representative of each pair of field acceptance bits. Replacing a value by that representative preserves both validations because all other rules see only presence. It can only decrease the message, so a least witness survives. Budgets can therefore run out on different inputs in the two modes.

`edit 0 a 100|get;-;-;-;-#get;2;- a!=null#get;2;-` keeps up to eight edits after the base. Within one edit separate replacements by bars. Each gives an operation, zero-based side in declaration order and a complete schema. Parsing and comparison finish before commit. A rejected edit prints the still-current revision. Each new revision counts reused directions. The domain, limit and operation list stay fixed. A hit needs both normalized schemas to match, including rule order and endpoints.

Before publication, each operation must supply exactly four answers with the expected run, revision, name and distinct directions. A run counts attempts, a revision counts commits. The owner matches cache hits to the previous report and checks fresh answers independently in [audit.vva](audit.vva). Within each sender-allowed set of keys, either the receiver rejects that whole set or a rejection needs at least one bad value. Try the minimum sender tuple in the former case. In the latter, force each possible offending key to its first rejected sender value and minimize every other key. Taking the best candidate across at most 64 sets checks both the witness and its minimality. No candidate means inclusion. The audit also checks whether any sender tuple exists. `batch 0 a 100 reverse|get;-;-;-;-` exercises delivery. Replace `reverse` with `ok`, `missing`, `repeat`, `direction`, `operation`, `batch`, `run`, `revision`, `contents` or `cache` for controls.

Stage 11 runs `speed.vva` with only `--grant clock --grant out`. The three workloads in [speed.txt](fixtures/speed.txt) use keys a,b and M=2. Timing starts after parsing and covers one fresh four-direction report including search, revalidation and formatting. Columns give nanoseconds, presence sets visited, assignments tested, retained direction answers, witnesses, byte length and report. The harness compares every counter and full report before printing times. The Rust witness uses full enumeration for verdicts and a separate timed path for both variants.

[Compiler controls](mistakes/) check escaping a local slice, treating request text as static, changing a borrowed rule, mixing required and optional values, reusing a moved report and joining twice. Every negative case fixes the expected diagnostic and line. Each has a passing twin checked for its value. Rust uses the same bodies with a scoped thread for the join. Schema grammar, budgets, message validity, freshness and complete replies remain runtime checks.

## Scoped clients

[rolling.txt](fixtures/rolling.txt) uses `threads 0 a,b 100 reverse|` followed by the same base and edits as `edit`. Use `normal` for old then new or `reverse` for new then old delivery. Both closures in `std::task::spawn` finish before it returns. The caller joins once before propagating either error. Slots 0 and 1 retain their normalized schemas and answers across revisions regardless of the Linux thread running them. They read one proposal, sending only changed operations, each with both client directions. An unchanged operation can be filled from the previous slot only after both inputs match. The owner verifies both deliveries, assembles operation batches, checks the entire report against a fresh serial search, then replaces both slots and the report together.

The other modes test the first edit. `idle` requires no changes in either slot. `stale` substitutes the previous old-client response and `retag` puts its old answer under the new tag. The fixture changes only responses. `drop`, `duplicate`, `misroute` and `corrupt` test a missing change, repeated slot, wrong direction and wrong normalized operation. The harness repeats each refused edit without injection to test recovery.

The pinned library exposes scoped tasks. These are design implications for other delivery models, without calls to those APIs.

- A phase would preserve each producer's sends in order, grouped by producer. Use position and client tags to transpose those groups into operation order, then client and direction order.
- A pool would need exactly one shutdown returning the old and new slot states in that order. Rejecting superseded replies does not roll back worker writes. Workers would have to keep changes as proposals until the owner's identity, contents, completeness and revision checks pass.
- A stream would yield a step in slot order. Buffer by revision and operation before publication, since slots may skip different operations. An empty change list is a live reply. Returning `None` retires a producer for that stream.

## Scope of the checks

Python builds independent sets of tuples including absence and takes directed differences. Rust enumerates key sets by size and tries complete assignments without grouping. Its scoped comparison uses a joined worker and the calling thread. The models check the supplied fixtures, including selected short budgets. An arbitrary budget can end earlier in exhaustive Rust than in the reduced search. The harness uses written error expectations for malformed inputs and delivery faults. It checks the emitted paired call, runs all records at grant 1 and repeats the threaded histories at 2 and 4. The native sampler counts Linux tasks including the caller during 192 repetitions. Sampling can span thread starts and exits. A grant, two logical slots, and an observed task count measure different things.

These checks make no claim about nested JSON, escaped keys, unrestricted numbers, or compatibility outside the selected vocabulary. Standard stream framing, schema and edit bounds apply per invocation. The comparison budget is per direction per search. The owner audit and fresh serial verification are additional bounded work.
