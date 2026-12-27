# One abduco session across two clients

[session.vva](session.vva) translates the single writable client path of
[abduco](https://github.com/martanne/abduco/tree/8c32909a159aaa9484c82b71f05b7a73321eb491)
by Marc André Tanner ([ISC](LICENSE)). Detach ends one call to `attached`.
The server keeps the child and the PTY master, discards output between
clients and retains the exit code until a client acknowledges it.

## Run the comparison

Use Linux x86-64 with procfs, Unix sockets, PTYs, Python 3.11+, cc, libutil
and /usr/bin/awk. From the valvalia root, with a built compiler and a fresh
destination for the upstream checkout, run

```sh
git clone https://github.com/martanne/abduco.git target/abduco-c
git -C target/abduco-c checkout --detach 8c32909a159aaa9484c82b71f05b7a73321eb491
python3 examples/abduco/check.py target/valvalia target/abduco-c
```

[The check](check.py) verifies the C inputs by SHA-256 and builds the original.
It uses the original client against both servers, with a fresh private
directory, the name `./room` and fixed terminal modes. It compares full PTY
bytes and client exit codes for the attached and initially detached true,
false, exit 42 and 1,000-line awk cases from the upstream testsuite.
The detached cases attach only after the child is reaped.

A ninth session starts [a child](child.py) that prints a marker and waits
for input. It reports 28×91, observes a resize to 35×103, then accepts
`continue` from a new client at 42×109 and exits with 37. The test checks
the PID across detach, its disappearance on reap and termios restoration
for each client. The server checks that a second wait reports ECHILD.
The test also moves the child into the first client call in a temporary
copy. Both engines must match the first transcript, lose the child at
detach and fail to continue on the second client with the missing owner
diagnostic.

## Boundary

The server uses World, an explicit executable and arguments, a private
Unix listener and an absolute 30-second readiness deadline. It speaks the
original little-endian content, attach, detach, resize and exit packets.
The host passes a PTY pair over a second socket and applies window sizes
to its copy of the master. The child calls setsid and TIOCSCTTY when the
original forkpty has not done so. The host also checks detach and reap
notifications. Only valvalia spawns and waits for the translated session's
child.

This fixture assumes trusted, responsive peers and a child that keeps
the slave open until exit. Packet I/O and child wait can block. The test
host limits individual waits to 15 seconds and removes the sockets.
There is no daemon setup, session listing, PID announcement, concurrent
client arbitration, read-only mode or general child-terminal capability.

## Keep a screen across clients

[The session viewer](../session_viewer.vva) uses the same child and server
loop with an [avt terminal](../avt/README.md). The terminal starts at 8×3
with four history rows. Every PTY read updates it, including reads between
clients. The decoder carries up to three incomplete UTF-8 bytes across
reads, resizes and connections. Each malformed sequence yields U+FFFD.
A partial character at EOF yields one final U+FFFD.

Run [the viewer check](check_viewer.py) on the same Linux host with
Python 3.12 and [the Rust screen check's inputs](../avt/README.md#check-terminal-snapshots).

```sh
python3 -B examples/abduco/check_viewer.py target/valvalia /path/to/avt /path/to/unicode-width-0.2.2.crate
```

Three clients share [one child](viewer_child.py). The child starts a red
color command before detach, finishes it while detached and starts an
underline command. It finishes that command after reattach, then splits
a four-byte character across the second detach and reattach. The last
client resizes to 80×26 and asks the child for its size. The check replays
the PTY read boundaries, decoded text and resizes in Rust. Both engines
must match each attached frame, keep the same PID across detaches and reap
once with status 37. Resetting the terminal at each resize must give a
fresh screen on the first reattach and fail the comparison. A separate
session ends with an incomplete character before any client connects.
The first client must see the final replacement and the stored exit code.

The viewer needs a dedicated client. After the initial attach and resize
pair, each live resize and each PTY read, the server sends a complete
[snapshot](../avt/snapshot.vva) in one or more content packets. A final
replacement at EOF also emits a frame. Concatenate packet bodies to read
a little-endian u32 PTY byte count (zero for resize and EOF), a little-endian
u64 snapshot byte length and that many UTF-8 bytes. Client input and the
exit acknowledgement keep the original format. While detached, the private
host receives V followed by a little-endian u32 count for each read so it
can wait for consumption before reconnecting. The ordinary server keeps
its original byte stream. Full snapshots require memory and bandwidth
proportional to the retained screen. This example supplies screen data
only and depends on the private PTY host above.
