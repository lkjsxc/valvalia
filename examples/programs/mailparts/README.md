# Mail Parts

Read one invented email on stdin. Only arguments, input and output are granted.
Run from the repository root with the prebuilt compiler and its adjacent library.

```sh
V=$VALVALIA_COMPILER
printf 'Subject: Example\r\n\r\nOne' | "$V" run examples/programs/mailparts/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant args --grant input --grant out -- headers
for e in interpreter native; do
    python3 -B examples/programs/mailparts/check.py "$e" --through 12
done
```

The check uses Python 3, rustc (edition 2021) and the compiler named by
VALVALIA_COMPILER. The test-only batch transport accepts up to 1 MiB of
frames. Each has a decimal byte count, space, command, LF and exactly that
many bytes. Each response ends with an additional dot line.

`headers` reports the zero-based half-open root header range including the
empty CRLF line, media type and transfer encoding. Errors give a code and
a byte offset, which can equal the message length for unexpected EOF.
Read up to 65,536 bytes. Header lines have up to 998 printable ASCII bytes
before CRLF. Names use letters, digits and hyphens, followed by a colon.
Ignore case in names and type tokens and trim ASCII spaces around values.
No folding or repeated recognized fields. Ignore unrelated fields.
Use text/plain and 7bit by default. Also accept application/octet-stream.
The limits for the tree are 64 parts including groups, eight groups on one
path and 8,192 decoded bytes per leaf.

Use list (the default) or pass 1 to extract the root attachment.
A list row gives path, media type, name or dash, encoded body range and
decoded byte count. Extraction prints lowercase hex and LF. For a name use
Content-Disposition: attachment; filename="../x". A nonempty quoted
string allows printable ASCII except the double quote. A backslash is literal
and prints doubled. No paths are opened. 7bit permits bytes 1 through 127
with only paired CRLF line breaks and the same 998-column limit.

For multipart/mixed use one quoted alphanumeric boundary as in
Content-Type: multipart/mixed; boundary="b". The body starts with --b
on a line of its own, then a child with its own headers. Require at least
one child. The last line is --b-- with optional CRLF. No preamble or
epilogue. A group cannot be an attachment. Drop exactly one CRLF before
a delimiter when present inside the body. Use 1.1 for the first child.

Run `python3 -B examples/programs/mailparts/mutant.py native` or substitute
interpreter. The scratch copy changes the one-pair guard to a loop. The same
four comparisons must detect only the two losses on the two-pair message.

Nested groups have distinct active boundaries. Reuse after close is fine.
The tree is stored in file order, with a link past each subtree and slices
into the message. A path starts at 1 and adds a dot and a one-based child
number at each level. Groups, missing paths and unnamed leaves give separate
errors. Two attachments can have the same name.

Base64 accepts the standard alphabet, canonical final padding and complete
CRLF pairs, including inside a quartet. Limit encoded lines to 998 bytes.
A short group points to its first symbol, unused bits to the symbol holding
them and malformed CRLF to the lone CR or LF. For tests append @ followed
by comma-separated positive chunk lengths to a command. Any remainder is
one last chunk. Rust decodes the whole stream for comparison.

Quoted-printable permits printable ASCII (including literal spaces), =HH
in either case, hard CRLF and soft = followed by CRLF. Encode tabs as =09.
Missing hex digits at EOF point to =, invalid digits to the offending byte.
Tokens borrow the failing byte until the owner converts the error to offsets.
The consumer uses the concrete Printable decoder because a bounded generic
consumer with the same fallible loop is refused by the pinned compiler.

Except for the root-header diagnostic, parse the whole structure first,
then validate every leaf. The first bad leaf in file order wins. Report
its first detected error, including the encoded byte which would take the
output over 8,192 bytes. Only resolve a path and render the result after
validation. Failure emits one error line and no listing or attachment bytes.

For serial worker checks append |slots|budget, e.g. list|3|64. Use one
to four slots, with a positive byte budget per pass. A slot retains the
decoder until a separate finish request or a failure. A reply owns a
message number, path, chunk index and bytes or offsets. The owner rebuilds
the failing input view and checks its range. The Rust comparison runs
whole leaves in scoped workers and returns results in file order.

Try the [two reports](fixtures/two-reports.txt) from the repository root.
The fixture is stored with LF to make it easy to inspect. Restore CRLF on
input. The first attachment yields 414200 and the second yields 4200.

```sh
for cmd in list 1.1.1 1.2 '1.1.1|2|1'; do
    sed 's/$/\r/' examples/programs/mailparts/fixtures/two-reports.txt |
      "$V" run examples/programs/mailparts/main.vva --no-store --library-dir "${V%/*}/library" --engine interpreter --grant args --grant input --grant out -- "$cmd"
done
```

Append a third field for up to 4,096 manual passes. For example
1|1|64|2/0/2/F reads two bytes, pauses, reads two more and finishes.
Use commas between slot actions and / between passes. Zero waits, numbers
are maximum byte counts, F finishes a fully read leaf. Even empty leaves
need F. Passing the end without F leaves the schedule incomplete. Early
finish and incomplete errors give the zero-based pass in place of an offset.

A fourth field selects delivery controls. For example list|2|64||reverse,audit
delivers in reverse slot order and offers a future chunk and a wrong path
before each correct reply, then offers its ticket again. The owner checks
rejection counts and unchanged receipts. In consecutive batch frames retain
saves the first batch and replay offers it before a new one with matching
path and chunk. The old message number must be refused. Use cancel to abort
after join two, before delivery. Release every assigned slot on all exits.
A failed or cancelled request publishes no accumulated output.

## Reproduce the timings

From stage 11 the check also runs the timing entry with input, out and clock.
Read lines beginning with TIME as engine, shape, byte budget, encoded input,
decoded output, passes, data batches, empty batches, finishes, peak logical
output bytes, digest and elapsed nanoseconds. A budget of 65536 reads whole
bodies. The 18 cases put 18 equal 256-byte blocks in 18 leaves, one leaf
or four leaves holding 1, 2, 14 and 1 blocks. They contain no padding or
soft breaks. 64-byte cuts can still split hex escapes.

Each interval covers one slot decoding all leaves, including dispatch,
validation, returned batches and receipts. Count the last finish as a pass.
The peak excludes capacity, duplicate storage during a copy, rendering
and the separate untimed reference. It equals the full decoded length
because publication waits for the last leaf. Rust uses the whole-body
decoder on complete token prefixes in each block and checks against an
unchunked reference. It times its own loop without the valvalia slot protocol.
Compare the work of each implementation on identical bodies. A single
interval is sensitive to host load and does not establish a throughput bound.

A large run may be split into independent checks. Run each with the
same engine and stage using `--only corpus` and `--only speed`.
This starts a fresh process for each check. The corpus always keeps
its batch intact, including the two messages in the replay test.
The speed run uses the timing entry and a separate batch.

For a reduced iterator measurement, run this for each engine. Expect
1,512 tokens and elapsed nanoseconds.

```sh
"$V" run examples/programs/mailparts/fixtures/token-cost.vva --no-store --library-dir "${V%/*}/library" --engine native --grant clock --grant out
```

[Observed timings](timings.md) include the original byte loop and the complete-token path.

## Compiler checks

Use --only mistakes for six small pairs. The harness runs each working
[fixture](fixtures/mistakes/) and changes one expression in a scratch copy.
It requires a refusal at the recorded site and checks the working output.
Rust checks the first five pairs with the same data, using scoped threads
in place of a paired call. Rust has no matching stdout capability rule.

| Broken expression | valvalia | Rust |
|---|---|---|
| Return a view of the local copy | E_BORROW | E0515 |
| Give away the live boundary owner | E_BORROW | E0505 |
| Edit input while decoding | E_BORROW | E0502 |
| Use a sent batch | E_MOVE | E0382 |
| Share an exclusive decoder across arms | E_BORROW | E0499 |
| Pass stdout to a worker | E_AUTHORITY | outside comparison |
