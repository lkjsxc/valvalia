# Compare suspended computations under a named driver

This experiment searches for a concrete counterexample to a refactoring.
It uses ordinary suspension, calls and cleanup. The compiler and the checked
valvalia IR rules stay unchanged. A successful search for agreement covers
only the named observer and the finite table and depth in the request.

From this folder on Linux x86-64, set `V` to the absolute path of a built
valvalia compiler. Use Python 3.11 or later. Run the complete check with

```sh
python3 -B check.py "$V"
```

Add `--keep NEW_DIRECTORY` for the expanded source, checked IR, search and
replay bytes, selected inputs, standalone replay ELF and negative cases.
To run the comparison on its own, edit copies of [the program](programs.vva)
and [the requests](requests.vva) and pass the two paths to

```sh
python3 -B compare.py "$V" programs.vva requests.vva
```

The sample includes deliberate differences. The command exits with 1 on any
refusal, 2 on unknown without refusal, 0 when all requests agree within their
bounds and 3 for a failed experiment such as a compiler refusal or trap.

## What the programmer writes

```rust
#[compare_turns(forward, reverse, driver = observe, replies = "DKR", depth = 1)]
fn keep_state();
```

The separate request file consists solely of such declarations, in order.
The external [expander](compare.py) consumes the whole file. The stock
compiler only sees ordinary definitions in the expansion. Use simple names,
a nonempty ordered set of distinct ASCII letters, digits or dots and a
nonnegative depth in external replies. The two functions take the operations
argument. Their ordinary driver takes a common turn and a shared byte slice
and returns `Option<String>`. For fixed extra inputs, use an ordinary wrapper
like `race`. Supply a single-file program without entry points. Reserve the
comparison names, `COMPARISONS`, `Answer`, `compare` and the functions in
[search.vva](search.vva) for the expansion.

The driver maps each symbol to its reply or action. It decides which operations
consume a choice. In `observe`, setting a state consumes none. A stop takes D
(discard), K (keep) or R (resume). D gives 80 twice. K gives 83 and 85, so
the search stops at K. With just R the results are 5 and 3. The driver can
also give a finite word an end marker, as `finish_line` does with EOF.

Append `, cleanup` after the depth to pass a fresh `&RefCell<String>` to each
function and its driver as their last argument. The wrapper reads this log
after the driver returns. In `audit`, dropping the continuation runs two
destructors before the driver records 9. The result and log are distinct,
length-framed UTF-8 values. Only explicitly recorded cleanup is visible.

## What the answer means

Both sides start fresh at the empty word, then at each word in increasing
length and table order. A completed pair is two `Some` answers. A driver uses
`None` when it needs more input. Neither the intermediate requests nor the
teardown of a pending probe can distinguish a pair.

- **Refused** gives the first completed pair with different results or logs.
- **Unknown** means no such witness was found and a prefix completed on
  just one side or some word at the bound still needed input.
- **Accepted** means all completed pairs agreed, neither side finished alone
  and all words at the bound completed. Pending pairs at shorter lengths
  count separately. This says nothing about larger bounds or other drivers.

The [reader](reader.py) checks the emitted numeric start, join and driver
calls in the generated wrappers, their choice arguments and the dispatch
targets. It expects the current unoptimized IR shape. It independently
enumerates expected prefixes, checks framing and recomputes the verdicts.
The interpreter and native engine must emit identical bytes. A second entry
replays each first difference, or one selected control input for agreement
or unknown, on both engines and as a separate executable. Only the outer
entries get output and the replay input. The paired wrappers declare empty
authority. This is a tool for reviewed programs and drivers. The call audit
cannot establish the correctness of lowering or the meaning of an observer.

The [test](check.py) checks every observed pair against independent expectations.
It also redirects one admitted call from `positions` to `winner`, checks for
a changed replay and rejects the stale association with the source request.
Two source edits must still give E_MOVE and E_SUSPEND before execution.

The decoder and round excerpts come from `examples/programs/shorttape/main.vva`
and `examples/programs/echogate/main.vva` at `427460cfc`. The comparisons
cover the decoder and a round with recording `..RRR`. They omit stream
framing, chunk validation and the rest of each application.

Search cost grows exponentially with depth for multiple choices. The depth
must fit a valvalia `usize`. The enumerator holds one word and a vector of
offsets. The tool writes full transcripts to disk. Host, compiler and runtime
limits apply. Use an external deadline for drivers that may diverge.
An interrupted or failed run gives no assurance.

## Typed chunks and end of input

Run the Short Tape experiment separately with the same compiler and Python.

```sh
python3 -B chunks.py "$V"
```

[The driver](chunks.vva) stages bytes until a chunk closes. Each input line
encodes a word of `Byte(a)`, `Byte(b)`, `Byte(c)`, `ChunkEnd` (`|`) and
`Eof` (`$`). A byte starts or extends a chunk. Only a nonempty chunk may end
with `|`, and another byte must follow before EOF. EOF can also close the
empty tape. Nothing follows EOF. A prefix may stop while waiting for more
input. Only the line observer supplies a missing EOF, and it leaves a
trailing separator pending.

The [check](chunks.py) visits every word through five events in order of
length and then `abc|$`. It checks invalid words separately. For each valid
word it runs the unchanged Short Tape decoder inside a suspended adapter,
and a decoder that commits a pending `ab` at the first separator. Only the
latter fails on `ab|c$`. On `abc$` both return `[a,bc] 0`.

The check also inserts or omits a separator in each of the five gaps in
`abcaab`. All 32 chunkings with EOF must agree with the independent
[segmentation search](check.py) and the decoder that carries its pending
command across each boundary. Eight expose the early jump. Without EOF,
or if one decoder reads once more after EOF, the explicit observer reports
an unfinished pair. The search retains all rows even after finding a witness.

The test changes only the import behind `watch`. Both declarations are named
`observe` and have the same signature. It checks the exact numeric call
changes, rejects each stale association independently and runs the selected
words with the new binding. Add `--keep NEW_DIRECTORY` to inspect both IR
files, the transcripts, `main.in` (groups separated by a line containing
`#`), `replay.in` and the standalone `replay` executable. A successful
check exits zero, including the intended refusals and unknowns. The input
language and five-event search belong to this fixture alone. The results
grant no new compiler facts.
