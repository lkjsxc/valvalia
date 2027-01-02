# A Wayland window

[main.vva](main.vva) opens one fixed 320 × 240 window on Linux x86-64.
Run from the repository root with an absolute path to a Wayland socket.
For a session using the usual relative display name, set it as follows.

```sh
export VALVALIA_WAYLAND_SOCKET="$XDG_RUNTIME_DIR/${WAYLAND_DISPLAY:-wayland-0}"
target/valvalia build examples/programs/wayland/main.vva --no-store \
  --grant socket=unix:env:VALVALIA_WAYLAND_SOCKET --grant storage \
  --grant clock --grant out --grant exit -o target/wayland
target/wayland
```

The program gets a connected Unix stream, anonymous file creation, a
clock for deadlines, stdout and exit status. It speaks the
[Wayland wire protocol](https://wayland.freedesktop.org/docs/book/Protocol.html)
directly. It binds version 1 of `wl_compositor`, `wl_shm` and stable
`xdg_wm_base`. A bufferless commit asks for the first configuration.
After acknowledging it, the client sends one anonymous file descriptor
with `wl_shm.create_pool`, attaches one XRGB8888 buffer and commits.
It never rewrites the backing storage.

The client prints `frame done` on the frame callback and waits for
`xdg_toplevel.close` or compositor disconnect. It responds to pings and
acknowledges later configurations. Input, resizing and redraws are outside
this example. Startup through the callback has a 15-second deadline, so
a compositor that keeps the window hidden can cause a timeout. Errors
print a Linux errno and set exit status 1.

## Headless check

Use Python 3 with Pillow, Weston 13 with the headless backend, Pixman and
kiosk shell, and `weston-screenshooter` on PATH.

```sh
python3 examples/programs/wayland/check.py target/valvalia
```

[check.py](check.py) sends a split registry announcement, tests the
initial requests, ping reply and close, then checks missing globals,
truncated input and invalid lengths. These five cases run natively.
For each engine it starts a private Weston with the debug protocol
enabled for capture. After the callback it compares all 76,800 RGB pixels
in Weston's screenshot with the expected bytes, stops the compositor,
checks client exit and removes the temporary files.
