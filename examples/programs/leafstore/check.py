"""Independent byte-for-byte model for Leaf Store."""
import argparse
import os
from pathlib import Path
import random
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MAIN = HERE.relative_to(ROOT) / "main.vva"
COMPILER = os.environ["VALVALIA_COMPILER"]


def hx(b):
    return b.hex() or "-"


class Model:
    def __init__(self):
        self.rows = {}
        self.commands = []
        self.expected = []

    def put(self, k, v):
        self.commands.append(f"put {hx(k)} {hx(v)}")
        self.rows[k] = v

    def get(self, k):
        self.commands.append(f"get {hx(k)}")
        self.expected.append(hx(self.rows[k]) if k in self.rows else "?")

    def scan(self, lo=b"", hi=None):
        self.commands.append(f"scan {hx(lo)} {hx(hi) if hi is not None else '*'}")
        self.expected.extend(f"{hx(k)} {hx(v)}" for k, v in sorted(self.rows.items())
                             if k >= lo and (hi is None or k < hi))
        self.expected.append(".")


def workload():
    m = Model()
    r = random.Random(812)
    keys = [b"", b"\xff" * 23, b"\0", b"\0\0"]
    keys += [r.randbytes(r.randint(1, 12)) for _ in range(300)]
    for i in range(2000):
        k = r.choice(keys)
        op = r.randrange(100)
        if op < 55:
            m.put(k, r.randbytes(r.randint(0, 24)))
        elif op < 98:
            m.get(k)
        else:
            m.scan(k, r.choice(keys))
    m.scan()
    return m


def run(engine, model):
    command = [COMPILER, "run", str(MAIN), "--engine", engine,
               "--grant", "input", "--grant", "out"]
    data = "".join(c + "\n" for c in model.commands).encode()
    expected = "".join(c + "\n" for c in model.expected).encode()
    p = subprocess.run(command, cwd=ROOT, input=data, stdout=subprocess.PIPE, timeout=900)
    p.check_returncode()
    if p.stdout != expected:
        pos = next((i for i, (a, b) in enumerate(zip(p.stdout, expected)) if a != b),
                   min(len(expected), len(p.stdout)))
        raise AssertionError((pos, p.stdout[pos:pos+100], expected[pos:pos+100]))
    return len(model.expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", required=True, type=int, choices=range(1, 2))
    args = parser.parse_args()
    start = time.monotonic()
    n = run(args.engine, workload())
    print(f"{args.engine} through {args.through} complete, {n} matching lines, "
          f"{time.monotonic()-start:.3f}s")


if __name__ == "__main__":
    main()
