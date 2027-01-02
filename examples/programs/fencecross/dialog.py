"""Check each reply before sending the next line, including a rejected edit."""
import argparse
import os
import re
import select
import subprocess
import time

from check import command
from oracle import streaming, spec, samples, SQUARE


def messages():
    yards = {"zen": [SQUARE], "ace": [SQUARE]}
    batches = [[(0, -1, 1)], [], [(3, 1, 1)], [(6, 3, 1)], [(16, 1, 1), (20, 1, 1)]]
    fixes = {0: (3, 1, 1), 2: (3, 3, 1), 3: (0, 1, 1)}
    for mode in ("live", "pair", "reverse", "audit"):
        yield spec(mode, yards, bins=(1, 3)), "ready"
        _, answer = streaming(yards, batches, mode, fixes)
        blocks = iter(re.split(r"\|(?=finish|batch |replace |rejected )", answer))
        for i, batch in enumerate(batches):
            if i == 1:
                yield "p 1 0 0 p 0 0 1 cut", "error 6 time"
                yield "p 1 1 2 cut fix 0 1 1", "error 6 trailing"
                yield "p 1 1 2", "error 5 missing"
                yield "p 0 1 2 cut", "error 2 time"
                yield "fix 0 1 501", "error 4 range"
                yield "finish later", "error 2 trailing"
                yield b"\xff", "error 0 utf8"
            marker = " finish" if i+1 == len(batches) else " cut"
            yield samples(batch) + marker, next(blocks)
            if i in fixes:
                yield "fix %d %d %d" % fixes[i], next(blocks)
        assert next(blocks, None) is None
    yield "pair 3 1 z a + 0 0 1 1", "ready"
    yield "cut", "batch 0"
    yield None, "error 0 finish"


def exchange(engine, threads):
    args = command(engine, threads)
    args[args.index("threaded")] = "listen"
    rows = list(messages())
    assert rows
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            deadline = time.monotonic() + 60
            for i, (src, expected) in enumerate(rows, 1):
                if src is None:
                    proc.stdin.close()
                else:
                    message = src.encode() if isinstance(src, str) else src
                    proc.stdin.write(message + b"\n")
                    proc.stdin.flush()
                result = bytearray()
                while not result.endswith(b"\n"):
                    wait = max(0, deadline - time.monotonic())
                    if not select.select([proc.stdout], [], [], wait)[0]:
                        raise TimeoutError((i, src))
                    part = os.read(proc.stdout.fileno(), 65536)
                    assert part, (i, src, "early end")
                    result.extend(part)
                assert result == (expected + "\n").encode(), (i, src, expected, result)
            assert proc.wait(timeout=10) == 0 and proc.stdout.read() == b""
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    print(f"{engine} listen threads={threads} expected={len(rows)} completed={len(rows)} "
          f"matched={len(rows)} missing=0 complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--threads", type=int, default=2, choices=[1, 2, 4])
    args = parser.parse_args()
    exchange(args.engine, args.threads)
