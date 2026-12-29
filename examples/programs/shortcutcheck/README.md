# Shortcut Check

Read invented key maps and timed keys from a regular file called `scripts`.
The program has no terminal input and never invokes an action.

From the repository root, set `VALVALIA_COMPILER` to the compiler next to its
`library` directory. Run the example or the comparisons with Rust 1.97 (rustup)
and Python 3.

```sh
p=examples/programs/shortcutcheck
"$VALVALIA_COMPILER" run "$p/main.vva" --no-store \
  --library-dir "${VALVALIA_COMPILER%/*}/library" --engine native \
  --grant source="$p/fixtures" --grant out
python3 -B "$p/check.py" interpreter --through 10
python3 -B "$p/check.py" native --through 10
```

## Scripts

Separate independent scripts with a line containing one dot (LF on each side).
Do not put a separator after the last one. A script may begin with `show parse`
for normalized input, `show pairs` for all strict prefix pairs or `show lookup`
for a tree walk checked against a full scan. In the walk, + means a longer
choice exists and line 0 means there is no action here.

1. Write `map NAME WAIT` once or twice. After each header write zero or more
   `bind ACTION KEY ...` lines. Separate aliases on the same line with a
   space-delimited `|`. Action names may repeat. Sequences must be unique
   within a map. Pairs sort by the short sequence then the long one using
   ASCII key names, with prefixes first.
2. Write zero or more `key TIME KEY` lines. Key numbers start at 1 and follow
   file order even at the same time. Finish with `end TIME`.
3. Times are nondecreasing decimal milliseconds from 0 through 1,000,000,000.
   Wait uses the same bound and must be positive. Names have 1–24 ASCII
   letters, digits, underscores or hyphens. Empty lines do nothing.
   Each map has at most 256 sequences of 1–16 keys, each script at most 4096
   input keys. The line limit is 1024 bytes.

The owner opens only `scripts` under the read-only directory grant `source`
and writes to `out`. The UTF-8 input limit is 1 MiB and output limit is
4 MiB for the whole file. A file error replaces all output. Each script is
validated before replay. A script error gives a 1-based line, field and code.
Each response ends with a dot line.

## Trace

The default output lists each map's decisions in key order. Every row gives
the map, `action` or `literal`, name, inclusive first and last key number,
decision time and reason. A leaf fires immediately (`exact`). A first key
with no outgoing edge passes through (`unbound`). A path with extensions
waits. If a later key rules them out, the longest complete prefix wins, or
the first literal if none completed (`mismatch`). All unused keys, including
the one which ruled out the extensions, go through the root again with
their original numbers and the same decision time.

Each pending path expires one wait after its most recent key. The next key
replaces the deadline if a path remains open. A timeout takes precedence at
the same time as a key or end. A flush consumes the whole buffer, repeatedly
choosing the longest binding or one literal. A prefix that still has a
longer choice at release gets `timeout` or `end`. A replayed suffix that
needs no more input retains its own reason at the release time.

For [the tie example](fixtures/tie) the two decisions are

```text
m action go 1 1 5 timeout
m action go 2 2 10 timeout
```

Moving the second key one millisecond earlier produces one `top` at 4.
The test driver changes just the equality case in a temporary copy and
requires `top` at 5 there, preserving the 4 ms control.

## Comparing maps

With two maps, the default replay ends with `first N` (or `first none`),
then `timing N OLD_MS NEW_MS` for each key whose decision time moved.
Each key gets its result's kind, name and entire range. Grouping two keys
under one command therefore differs from two invocations of that command.
Only the four result fields determine the first difference. A timeout
change alone can move every decision without changing that line.
`show trace` suppresses the comparison.

[The Python oracle](oracle.py) partitions at idle gaps, looks ahead to the
longest complete choice and independently finds when the final competing
extension failed. [The Rust witness](witness.rs) scans rows in input order
with both maps in a thread scope. The driver compares all outputs, including
1,170 scripts with 1–4 keys chosen from g and x and 0–3 ms gaps, starting at
zero with a 2 ms wait and ending 3 ms after the last key.

```sh
"$HOME/.cargo/bin/rustc" --edition=2024 "$p/witness.rs" -o target/shortcut-rust
target/shortcut-rust "$p/fixtures/tie"
```

## Serial batches

Start with `show batches` and give two maps. A line containing `pass`
sends the keys since the last pass, even if there are none. A line
`advance TIME` first sends any unsent keys, then advances time without
adding a key. `end TIME` sends any unsent keys before the final flush.
The same chronological order applies to keys, advances and end. At most
64 keys fit in a batch, with 128 passes per script including implicit ones.

For each pass, each map reports the first undecided key (`next`), the
last delivered key (`seen`) and the expiry time or `-`. The pending
range is next through seen, empty when next is one beyond seen. The
decisions that follow are new for that pass. A slot retains its tree,
current node, best binding index, pending numbered keys and deadline.
The packet owns its keys and is consumed at each call. No row or
spelling is borrowed from a packet.

After each pass, `settled N` covers the prefix both maps have decided.
`first` refers to that whole prefix and `timing` lists only newly settled
changes. Either map can have a decision that crosses the boundary. Its full
range is retained for the next comparison. No earlier key is reconsidered
once both sides have decided it.

In [this script](fixtures/advance) the new binding fires at 0. The old
binding has a longer alternative and waits through an empty pass. Advancing
to 5 reveals [the timing change](fixtures/advance.out) without another key.
For every pass Python and Rust replay the entire input so far independently.
Both omit the final flush until the explicit end.

## Checking delivery

`show delivery` runs the same passes with deliberately faulty deliveries.
Scripts are numbered from 1 in file order, including invalid frames. The maps
in a pair are 1 and 2. The owner checks both script, map and pass numbers
before reading either payload. It checks coverage from the previous frontier,
names against the consumed keys, decision time bounds and pending expiry.
These checks do not independently choose the winning binding.

The test sends the same map twice, an unknown map, a broken range and a
wrong deadline. It also submits a bad second reply through the publication
path and checks that neither log, the pass counter nor the output advanced.
The owner retries using the saved answers without replaying keys and then
rejects the same pair once published. The next pass also tries a stale reply.
The Python and Rust checks predict the rejection lines and independently
derive the expected decisions. Only valvalia injects the faults.

In this mode `cancel` can replace `end TIME`. It sends unsent keys, requires
at least one pass and discards both slots without a flush. The next delivery
test tries one real reply saved across cancellation. Even with the same
first pass, map names and key numbers, it belongs to a different script.
