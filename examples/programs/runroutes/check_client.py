"""Scripted RESP responses without depending on the writer or its parser."""
import os
import select
import signal
import socket
import subprocess
import time


def bulk(data):
    return b"$%d\r\n" % len(data) + data + b"\r\n"


def command(*parts):
    return b"*%d\r\n" % len(parts) + b"".join(map(bulk, parts))


def check(c, engine):
    ir = c.emit(c.HERE, "client_probe.vva")
    data = b"\x00\r\n\xff"
    large = bytes(range(256))*16
    script = [
        (b"+OK\r\n", b"stored\n"),
        (b"+NO\r\n", b"error 71\n"),
        (b"$-1\r\n", b"null\n"),
        (bulk(b""), b"bulk 0\n"),
        (bulk(data), b"bulk 4\n"+data),
        (bulk(large), b"bulk 4096\n"+large),
        (b"$4097\r\n", b"error 71\n"),
        (b"$2\r\na\r\n!", b"error 71\n"),
        (b"$-2\r\n", b"error 71\n"),
        (b"$01\r\nA\r\n", b"error 71\n"),
        (b"$1\r!x\r\n", b"error 71\n"),
        (b"$3\r\nab", b"error 32\n"),
        (None, b"error 110\n"),
    ]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(c.TIMEOUT)
        port = listener.getsockname()[1]
        args = [c.COMPILER, "run", ir, "--engine", engine, "--grant", f"peer=127.0.0.1:{port}",
                "--grant", "clock", "--grant", "ready", "--grant", "output"]
        with subprocess.Popen(args, stdout=subprocess.PIPE, start_new_session=True) as proc:
            try:
                for i, (reply, _) in enumerate(script):
                    key = f"sample{i}".encode()
                    expected = command(b"SET", key, data) if i < 2 else command(b"GET", key)
                    with listener.accept()[0] as conn:
                        conn.settimeout(c.TIMEOUT)
                        with conn.makefile("rb") as stream:
                            c.verify(stream.read(len(expected)), expected)
                            if reply is None:
                                start = time.monotonic()
                                conn.sendall(b"$30\r\na")
                                # A sliding timeout would keep accepting bytes.
                                for _ in range(12):
                                    if select.select([conn], [], [], 0.2)[0]:
                                        break
                                    conn.sendall(b"b")
                                else:
                                    raise AssertionError("drip extended the absolute deadline")
                                c.verify(stream.read(1), b"")
                                assert 0.5 < time.monotonic()-start < 2.5
                            elif i == 4:
                                for byte in reply:
                                    conn.sendall(bytes([byte]))
                                    time.sleep(0.002)
                            else:
                                conn.sendall(reply)
                out, _ = proc.communicate(timeout=c.TIMEOUT)
                assert proc.returncode == 0, out
                c.verify(out, b"".join(answer for _, answer in script))
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=c.TIMEOUT)
