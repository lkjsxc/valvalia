"""Compare wire bytes with an independent scalar model and optional local Redis."""
import contextlib
import shutil
import socket
import subprocess
import time

from check import HERE, TIMEOUT, client, read_resp, request, run, same


def model(rows, op, key, *args):
    if op == b"SET":
        rows[key] = args[0]
        return b"+OK\r\n"
    if op == b"DEL":
        return b":%d\r\n" % (rows.pop(key, None) is not None)
    if op == b"INCR":
        n = int(rows.get(key, b"0")) + 1
        if n >= 2**63:
            return b"-ERR counter\r\n"
        rows[key] = str(n).encode()
        return b":%d\r\n" % n
    same(op, b"GET")
    if key not in rows:
        return b"$-1\r\n"
    value = rows[key]
    return b"$%d\r\n" % len(value) + value + b"\r\n"


@contextlib.contextmanager
def redis(suite):
    command = shutil.which("redis-server")
    if not command:
        yield None
        return
    root = suite.fresh().resolve()
    with subprocess.Popen([command, "--port", "0", "--unixsocket", "test.sock",
                           "--save", "", "--appendonly", "no", "--dir", str(root)],
                          cwd=root, stdout=subprocess.DEVNULL) as proc:
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(TIMEOUT)
                deadline = time.monotonic() + TIMEOUT
                while not (root / "test.sock").exists():
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise TimeoutError("Redis startup")
                    time.sleep(.02)
                sock.connect(str(root / "test.sock"))
                with sock.makefile("rb") as reader:
                    yield sock, reader
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(TIMEOUT)


def peers(suite):
    program = suite.emit(HERE / "pipeline.vva", "pipeline")
    k = b"x\0\r\n"
    batches = [
        [(b"GET", k), (b"SET", k, b"\xff\0\r\n"), (b"GET", k), (b"DEL", k),
         (b"DEL", k), (b"GET", k), (b"SET", k, b""), (b"GET", k)],
        [(b"SET", k, b"-1"), (b"INCR", k), (b"GET", k), (b"INCR", k),
         (b"SET", k, b"9223372036854775806"), (b"INCR", k), (b"INCR", k), (b"GET", k)],
    ]
    rows = {}
    with suite.server(suite.fresh()) as port, client(port) as direct, redis(suite) as peer:
        cmd = [*suite.command(program), "--grant", "input", "--grant", "out", "--grant", "status",
               "--grant", "clock", "--grant", "ready", "--grant", f"peer=127.0.0.1:{port}"]
        for batch in batches:
            data = b"".join(request(*op) for op in batch)
            expected = [model(rows, *op) for op in batch]
            same(run(*cmd, data=data), b"".join(expected))
            direct.get(k, rows[k])
            if peer:
                sock, reader = peer
                sock.sendall(data)
                for answer in expected:
                    raw = read_resp(reader)
                    if answer == b"-ERR counter\r\n":
                        same(raw, b"-ERR increment or decrement would overflow\r\n")
                    else:
                        same(raw, answer)
        bad = subprocess.run(cmd, input=request(b"GET", k) * 9, timeout=TIMEOUT, capture_output=True)
        same((bad.returncode, bad.stdout.split()[:2]), (1, [b"REFUSED", b"pipeline"]))
    source = "Redis and model" if peer else "socket and independent model"
    suite.passed("22.pipeline", f"RESP peer {source}, binary pipeline, null, empty, zero, signed overflow, 8/9 commands")
