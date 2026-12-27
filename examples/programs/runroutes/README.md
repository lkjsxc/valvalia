# Run Routes

From the repository root, select a built valvalia compiler and a private loopback listener.

```sh
export VALVALIA_COMPILER="$PWD/target/valvalia"
D=examples/programs/runroutes
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$D/main.vva" --engine native \
  --grant output --grant root="$D/fixture" --grant listener=127.0.0.1:0 \
  --grant clock --grant ready --grant stop
```

Use the printed port for HTTP/1.1 GET or HEAD on `/runs` and `/runs/r7`.
Send SIGTERM to the printed stop-target to drain the service.
The cumulative checks start and stop private instances themselves.

```sh
nice -n 19 ionice -c 3 python3 -B "$D/check.py" interpreter --through 1
nice -n 19 ionice -c 3 python3 -B "$D/check.py" native --through 1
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
files together can occupy at most 256 KiB across up to 32 runs. The loader reads one
regular descriptor per file, verifies exact artifact lengths and checks each mtime
before and after reading. This assumes stable input and cannot detect a concurrent
writer restoring mtime. No file is reopened during request handling. Catalog errors
print a row and operation instead of publishing a port. The runtime acquires the
listener grant at entry, before application validation.

Run records list artifacts by ascending name with byte sizes. Runs are ordered by
ascending sequence and then ID. The engine owns HTTP framing and deadlines. Idle,
request, write and shutdown limits are 30, 15, 15 and 3 seconds.
