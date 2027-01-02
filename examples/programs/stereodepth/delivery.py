"""Require the first answer on a pipe before providing the second chunk."""
import os
import select
import signal
import subprocess
import time

import oracle


def receive(pipe, expected):
    deadline = time.monotonic() + 30
    data = b""
    while len(data) < len(expected):
        delay = deadline - time.monotonic()
        if delay <= 0 or not select.select([pipe], [], [], delay)[0]:
            raise TimeoutError(f"live delivery, received {data!r}")
        part = os.read(pipe.fileno(), len(expected) - len(data))
        if not part:
            raise ValueError(f"live delivery ended after {data!r}")
        data += part
    if data != expected:
        raise ValueError(f"live delivery got {data!r} expected {expected!r}")
    return data


def exchange(command, header, first, second, a, b):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          bufsize=0, start_new_session=True) as proc:
        try:
            proc.stdin.write(header + first)
            answer = receive(proc.stdout, a)
            proc.stdin.write(second)
            answer += receive(proc.stdout, b)
            proc.stdin.close()
            proc.stdin = None
            rest, _ = proc.communicate(timeout=30)
            if proc.returncode:
                raise ValueError(f"live delivery exit {proc.returncode}")
            return answer + rest
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def check(run, compare, root, compiler, flags, engine, rust):
    command = [compiler, "run", root / "live.vva", *flags, "--engine", engine,
               "--grant", "input", "--grant", "out", "--grant", "threads=2"]
    p = oracle.Scene(3, 2, 1, 0, 1, [1, 2, 7]*2, [1, 9, 7, 1, 2, 7])
    line, body = oracle.retry_case(p, [1, 1], 2, 9, 1, mode=13, reverse=1)
    data = (root / "fixtures/live.txt").read_bytes()
    if b" ".join(data.split()) != line.encode():
        raise ValueError("live request drift")
    wanted = (body + ".\n").encode()
    compare("live-rust", run([rust], (line + "\n").encode()), wanted)
    header, first, second = data.splitlines(keepends=True)
    a = b"early 1 0 0 D 0\n"
    prefix = wanted.split(b"complete\n", 1)[0]
    if not prefix.startswith(a + b"retry 2 history 1 0\n"):
        raise ValueError("live prefix drift")
    actual = exchange(command, header, first, second, a, prefix[len(a):])
    compare(f"live-{engine}", actual, wanted)
    # An incomplete chunk cannot release any part of a new row.
    other = [
        (header + first, a + b"incomplete 21 missing\n.\n"),
        (data[:-2], a + b"incomplete 26 missing\n.\n"),
        (data + b"99\n", prefix + b"incomplete 27 extra\n.\n"),
        (header + first.rstrip() + b" 3\n", b"incomplete 21 extra\n.\n"),
        (header.replace(b"2 1 1\n", b"3 1 0 1\n") + first + b"\n" + second,
         wanted),
    ]
    for i, (request, expected) in enumerate(other):
        compare(f"live-{engine}-{i}", run(command, request), expected)
    print(f"{engine} live expected=6 completed=6 early delivery, empty chunk and finish errors", flush=True)
