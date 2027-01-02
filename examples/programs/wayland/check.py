"""Check the client's frame against pixels captured by a private Weston 13."""
from contextlib import contextmanager
import os
from pathlib import Path
import select
import socket
from struct import pack
import subprocess
import sys
import tempfile
import time

from PIL import Image

SOURCE = Path(__file__).with_name("main.vva").resolve()
COMPILER = Path(sys.argv[1] if len(sys.argv) > 1 else "target/valvalia").resolve()
GRANTS = ["--grant", "socket=unix:env:VALVALIA_WAYLAND_SOCKET",
          "--grant", "storage", "--grant", "clock", "--grant", "out", "--grant", "exit"]


@contextmanager
def running(command, directory, env):
    with subprocess.Popen(command, cwd=directory, env=env, stdout=subprocess.PIPE) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def capture(directory, command):
    sock = directory / "wayland-test"
    env = dict(os.environ, XDG_RUNTIME_DIR=str(directory), WAYLAND_DISPLAY=sock.name,
               VALVALIA_WAYLAND_SOCKET=str(sock))
    env.pop("WAYLAND_SOCKET", None)
    weston = ["weston", "--backend=headless", "--renderer=pixman", "--shell=kiosk-shell.so",
              "--width=320", "--height=240", "--idle-time=0", "--no-config", "--debug",
              "--socket=" + sock.name, "--log=weston.log"]
    with running(weston, directory, env) as server:
        limit = time.monotonic() + 5
        while not sock.is_socket():
            if server.poll() is not None or time.monotonic() > limit:
                raise RuntimeError("Weston did not create its socket")
            time.sleep(0.02)
        with running(command, directory, env) as client:
            if not select.select([client.stdout], [], [], 45)[0]:
                raise RuntimeError("no frame callback")
            line = client.stdout.readline()
            if line != b"frame done\n":
                raise RuntimeError(f"unexpected client output {line!r}")
            subprocess.run(["weston-screenshooter"], cwd=directory, env=env, check=True, timeout=10)
            shot, = directory.glob("wayland-screenshot-*.png")
            with Image.open(shot) as image:
                if image.size != (320, 240) or image.convert("RGB").getcolors(1) != [(76800, (18, 52, 86))]:
                    raise RuntimeError("unexpected compositor pixels")
            server.terminate()
            if server.wait(timeout=5) != 0 or client.wait(timeout=5) != 0 or client.stdout.read():
                raise RuntimeError("unclean shutdown or extra client output")


def packet(obj, opcode, body=b""):
    return pack("<IHH", obj, opcode, 8 + len(body)) + body


def protocol_checks(root, native):
    # Fragment one global, coalesce the rest, and use server names unrelated to client IDs.
    opening = packet(1, 1, pack("<I", 2)) + packet(1, 0, pack("<I", 3))
    events = b""
    requests = b""
    for name, interface, obj in [(0, b"wl_compositor", 4), (43, b"wl_shm", 5), (7, b"xdg_wm_base", 6)]:
        string = pack("<II", name, len(interface) + 1) + interface + bytes(4 - len(interface) % 4)
        events = packet(2, 0, string + pack("<I", 3)) + events
        requests += packet(2, 0, string + pack("<II", 1, obj))
    sync = packet(3, 0, pack("<I", 0))
    ping = packet(6, 0, pack("<I", 123))
    replies = requests + packet(4, 0, pack("<I", 7)) + packet(6, 2, pack("<II", 8, 7))
    replies += packet(8, 1, pack("<I", 9)) + packet(9, 7, pack("<II", 320, 240))
    replies += packet(9, 8, pack("<II", 320, 240)) + packet(7, 6) + packet(6, 3, pack("<I", 123))

    def expect(peer, data):
        while data:
            part = peer.recv(len(data))
            if not part or not data.startswith(part):
                raise RuntimeError(f"unexpected request {part!r}")
            data = data[len(part):]

    path = root / "peer"
    env = dict(os.environ, VALVALIA_WAYLAND_SOCKET=str(path))
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        listener.listen()
        listener.settimeout(5)
        for event, error in [(events + sync + ping, 0), (sync, 19), (events[:10], 71),
                             (packet(2, 0, pack("<IIII", 1, 0xffffffff, 0, 1)), 71),
                             (pack("<IHH", 2, 0, 7), 71)]:
            with running([native], root, env) as client, listener.accept()[0] as peer:
                peer.settimeout(5)
                expect(peer, opening)
                peer.sendall(event[:3])
                time.sleep(0.01)
                peer.sendall(event[3:])
                if not error:
                    expect(peer, replies)
                    peer.sendall(packet(9, 1))  # xdg_toplevel.close
                peer.shutdown(socket.SHUT_WR)
                output = f"Wayland errno {error}\n".encode() if error else b""
                if client.wait(timeout=5) != int(bool(error)) or client.stdout.read() != output:
                    raise RuntimeError(f"wrong outcome for peer event {event!r}")


def check():
    with tempfile.TemporaryDirectory(prefix="vva-wl-", dir="/tmp") as tmp:
        root = Path(tmp)
        native = root / "client"
        args = [SOURCE, "--no-store", *GRANTS]
        subprocess.run([COMPILER, "build", *args, "-o", native], check=True, timeout=45)
        protocol_checks(root, native)
        print("native 5 peer cases passed", flush=True)
        for engine, command in [("native", [native]),
                                ("interpreter", [COMPILER, "run", *args, "--engine", "interpreter"])]:
            directory = root / engine
            directory.mkdir(mode=0o700)
            try:
                capture(directory, command)
            except Exception:
                log = directory / "weston.log"
                if log.exists():
                    print(log.read_text(), file=sys.stderr)
                raise
            print(f"{engine} 76800 matching Weston pixels", flush=True)


if __name__ == "__main__":
    try:
        check()
    except Exception:
        print("failed, expected 5 peer cases and 2 Weston captures", file=sys.stderr)
        raise
    print("complete 5/5 peer cases, 2/2 Weston captures")
