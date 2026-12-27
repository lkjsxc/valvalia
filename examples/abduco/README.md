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
