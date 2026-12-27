# Foreground terminal authority

A Linux x86-64 entry may request one affine `Terminal` with a named
`--grant tty` for parameter `tty`. The grant refers only to standard input
of this invocation. It permits querying the window, waiting for input and
temporarily changing the terminal settings. It confers no byte reads, writes,
descriptor access, signal handling, arbitrary ioctl, PTY or child transfer.
Grant `Stdin` to read and `Stdout` to draw. The caller supplies a foreground
terminal and keeps other readers and mode setters away for the session.
Changing the mode affects all users of that terminal.

```rust
let mut raw = std::io::raw_terminal(&mut tty)?;
let (columns, rows) = raw.size()?;
if raw.wait(80)? { input.read(&mut byte)?; }
raw.restore()?;
```

- Acquisition saves the kernel termios settings, then applies Linux
  cfmakeraw flags with VMIN 1 and VTIME 0 immediately, without flushing.
  Ctrl-C is an input byte. Reentry while active returns EBUSY. A failed
  acquisition leaves no active scope. Dropping the guard attempts restoration.
  Explicit restore reports the result and restoring an inactive grant succeeds.
- Size returns the kernel's column and row counts, including zero. Wait polls
  only fd 0 for input, hangup or error. Zero milliseconds samples immediately,
  a timeout returns false, and values over 2147483647 return EINVAL. It
  neither consumes nor reserves bytes. Check size after timeouts to detect
  idle resizes. The same queries work outside raw mode via
  `std::io::terminal_size` and `std::io::terminal_wait`.
- Settings live outside guest storage. On normal completion, early return or
  a runtime trap the host attempts to restore any outstanding snapshot before
  reporting completion. This also covers checked IR that omits restoration.
  Restore failure retains the snapshot for retry. Use explicit restore for
  error reporting. Cleanup cannot promise success after device loss, external
  changes, an unhandled signal, or death of the execution host. Applications
  can request `Stop` separately for cooperative termination. Screen contents,
  cursor state and escape sequences belong to the application.

The only new effects are `terminal_raw`, `terminal_restore`, `terminal_size`
and `terminal_wait`. Each requires an exclusive borrow of a genuine
`Terminal`. There is no conversion from a file, integer, World or Stdin.
The interpreter uses its own syscall broker. Native cleanup uses the grant
table on the common completion path and requires no guest stack or allocation.

Run `python3 -I tools/terminal-test.py target/valvalia` on Linux. The test
uses private PTYs and a pipe to observe both engines, including a program
that leaves raw mode active and traps.
