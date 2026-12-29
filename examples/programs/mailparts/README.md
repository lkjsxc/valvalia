# Mail Parts

Read one invented email on stdin. Only arguments, input and output are granted.
Run from the repository root with the prebuilt compiler and its adjacent library.

```sh
V=$VALVALIA_COMPILER
printf 'Subject: Example\r\n\r\nOne' | "$V" run examples/programs/mailparts/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant args --grant input --grant out -- headers
for e in interpreter native; do
    python3 -B examples/programs/mailparts/check.py "$e" --through 1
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
