"""A blocked producer can only make progress if the owner publishes each row."""
import os
import select
import subprocess
import time

from oracle import replies


def interactive(command, rows, suffix=""):
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    try:
        proc.stdin.write(f"{len(rows[0])} 4{suffix}\n".encode())
        expected = replies(rows, 4)
        deadline = time.monotonic() + 8
        for line, reply in zip([*rows, "end"], expected, strict=True):
            proc.stdin.write((line + "\n").encode())
            got = b""
            while len(got) < len(reply):
                ready, _, _ = select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))
                if not ready:
                    raise TimeoutError(f"no immediate reply for {line}")
                chunk = os.read(proc.stdout.fileno(), 4096)
                if not chunk:
                    raise EOFError(line)
                got += chunk
            if got != reply.encode():
                raise AssertionError((line, got, reply))
        proc.stdin.close()
        if proc.wait(timeout=2) or proc.stdout.read():
            raise AssertionError("extra reply or unsuccessful exit")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()
