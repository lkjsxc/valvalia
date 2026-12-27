# Resuming a darkhttpd download with a read-only document root

[main.vva](main.vva) translates the static-file path of
[darkhttpd.c at 71dd1e9](https://github.com/emikulic/darkhttpd/blob/71dd1e983d6b18b0d4cd6f80d07b7bb1e24c5df1/darkhttpd.c#L2387-L2536)
([ISC](LICENSE)). A client can request a few bytes across the 2 GiB
or 4 GiB boundary. The server uses the same open file for the modification
time, length and body. Replacing the pathname leaves this handle on the old
file. A writer changing that file in place can still change the result.

Both entries take a read-only document root, a listener, readiness,
clock and stdout. They share the request parser, inclusive range
calculation, conditional GET, headers and socket writes.

* `main` opens one `ReadFile`, asks for its length and modification time,
  and uses `read_at` to fetch just the requested bytes in chunks of at
  most 16 KiB. A short read resumes at the next offset. Early EOF
  ends the connection. HEAD requires no body read.
* `buffered` reads to EOF with a 64 KiB limit even for HEAD. The
  length comes from the buffer. This is the small-file control.

## Run on Linux x86-64

Use a flat directory of public, regular files.

```sh
mkdir -p target/www
printf '0123456789' > target/www/data.txt
target/valvalia run examples/darkhttpd/main.vva \
    --grant root="$PWD/target/www" --grant listener=127.0.0.1:8080 \
    --grant ready --grant clock --grant out
```

From another terminal, `curl -i -r 5-5 http://127.0.0.1:8080/data.txt`
returns 206 and the byte `5`. For the buffered control, append
`--entry buffered`. Add `--engine interpreter` to select that engine.

This foreground specimen serves one GET or HEAD per connection, serially.
Use HTTP/1.0 or HTTP/1.1 with UTF-8 request text up to 4,000 bytes. Receive
and send each have a 30-second deadline. File operations are synchronous.
The server supports one filename, the first byte range, exact
If-Modified-Since equality and a small MIME table for JPEG, TXT and HTML
with an octet-stream default. It retains the pinned Server header and
generated error text for comparison. Directory listings, keep-alive,
authentication, redirects, writable logs, pid files, daemonisation and
account switching are outside this profile.

## Compare with the original

Use Python 3 with assertions, GNU stdbuf, cc and a sparse-file filesystem.
From the repository root, with the pinned checkout at `/path/to/darkhttpd`,
run the following command.

```sh
python3 examples/darkhttpd/check.py target/valvalia /path/to/darkhttpd
```

[check.py](check.py) verifies the C and [upstream Python test](https://github.com/emikulic/darkhttpd/blob/71dd1e983d6b18b0d4cd6f80d07b7bb1e24c5df1/devel/test.py#L284-L480)
digests. It runs all 21 TestFileGet cases and all eight cases each from
TestLargeFile2G and TestLargeFile4G against the original and both engines.
The two large-file suites use the same test names, so each response is
indexed by suite and test. Runs use loopback ports, a fixed random seed,
fixed mtime and a longer client timeout. Thirteen further cases include
a multi-chunk transfer, HEAD with a range, a conditional range, an empty
file and reads starting at 2,147,483,648 and 4,294,967,296. Only Date and
its copy in generated error bodies are normalized. Every other response
byte must match, including Last-Modified and the absence of a body on HEAD.

The test checks the five entry grants and the two positioned file operations.
Each engine compares 51 responses on the positioned path and 33 on the
small-file control. A separate probe replaces the pathname after reading
metadata and checks both the held and fresh handles. The compiler must
refuse a write added to the ReadFile path. The test also runs three wrong
translations on each engine. An exclusive end drops the byte at 5-5.
A signed 32-bit offset loses three bytes at 2 GiB. An unsigned 32-bit
offset can still address 2 GiB, but wraps to zero at 4 GiB and reads
three zero bytes from a hole in place of `00 01 02`.
