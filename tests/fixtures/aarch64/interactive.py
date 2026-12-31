"""Compare the two interactive examples on private Linux endpoints."""
import http.client
import os
from pathlib import Path
import select
import signal
import socket
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "examples"))
from abduco import check_viewer as viewer

COMPILER, QEMU, WORK = (Path(arg).resolve() for arg in sys.argv[1:])


def engines(name, *grants):
    """Give all three consumers exactly the same serialized valvalia IR."""
    ir = WORK / f"{name}.vvair"
    source = ROOT / "examples" / f"{name}.vva"
    subprocess.run([COMPILER, "ir", source, "--no-store", "-o", ir], check=True)
    yield "interpreter", [COMPILER, "run", ir, "--no-store", "--engine", "interpreter", *grants]
    for arch in ("x86_64", "aarch64"):
        image = WORK / f"{name}-{arch}"
        subprocess.run([COMPILER, "build", ir, "--no-store", "--target", f"{arch}-linux",
                        *grants, "-o", image], check=True)
        yield arch, [QEMU, image] if arch == "aarch64" else [image]


def read_number(server, field):
    assert select.select([server.stdout], [], [], 90)[0], field
    line = server.stdout.readline()
    key, value = line.split()
    assert key == field
    return int(value)


def http_response(engine, interpreted):
    server = subprocess.Popen(engine, stdout=subprocess.PIPE, bufsize=0, start_new_session=True)
    try:
        port = read_number(server, b"port")
        target = read_number(server, b"stop-target")
        if interpreted:
            assert os.getpgid(target) == server.pid and target != server.pid
        else:
            assert target == server.pid
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=45)
        try:
            connection.request("GET", "/ok.txt", headers={"Connection": "close"})
            reply = connection.getresponse()
            body = reply.read()
            assert reply.status == 200 and body == b"ok\n"
            headers = [(k, v) for k, v in reply.getheaders()
                       if k.lower() not in ("date", "x-elapsed-nanoseconds")]
        finally:
            connection.close()
        assert server.poll() is None and os.getpgid(target) == server.pid
        os.kill(target, signal.SIGTERM)
        assert server.wait(45) == 0
        return headers, body
    finally:
        if server.poll() is None:
            os.killpg(server.pid, signal.SIGKILL)
            server.wait()
        server.stdout.close()


def check_http():
    docs = WORK / "http-root"
    docs.mkdir()
    (docs / ".http-policy").write_bytes(b"60\n60\n60\n2\n")
    (docs / "ok.txt").write_bytes(b"ok\n")
    grants = ("--grant", "output", "--grant", f"root={docs}", "--grant", "listener=127.0.0.1:0",
              "--grant", "clock", "--grant", "ready", "--grant", "stop")
    results = [http_response(engine, arch == "interpreter") for arch, engine in engines("http", *grants)]
    assert results[0] == results[1] == results[2], results
    print("ok HTTP response and graceful stop on all three routes", flush=True)


def detached_snapshot(work, engine):
    # The detached case from examples/abduco/check_viewer.py also tests an
    # incomplete UTF-8 scalar on EOF, descriptor transfer and the child's exit.
    work.mkdir()
    command = [str(Path(sys.executable).resolve()), "-I", "-S", "-c",
               r"import os; os.write(1, b'done\xe2\x82')"]
    with viewer.session.server(work, engine, "-n", command, False) as host:
        total = 0
        while total < 6:
            host.expect(b"V")
            total += int.from_bytes(viewer.read(host.control, 4), "little")
        assert total == 6
        host.expect(b"E\x00")
        with socket.socket(socket.AF_UNIX) as sock:
            viewer.connect(sock, work)
            viewer.send(sock, viewer.RESIZE, struct.pack("<HH", 3, 8))
            host.resize((3, 8))
            consumed, snapshot = viewer.frame(sock)
            assert consumed == 0 and snapshot
            viewer.acknowledge(sock, 0)
    return snapshot


def check_viewer():
    snapshots = []
    for arch, engine in engines("session_viewer"):
        if arch == "interpreter":
            engine.append("--")
        snapshots.append(detached_snapshot(WORK / f"pty-{arch}", engine))
    assert snapshots[0] == snapshots[1] == snapshots[2]
    print("ok PTY child, detach, final snapshot and reap on all three routes", flush=True)


if __name__ == "__main__":
    check_http()
    check_viewer()
