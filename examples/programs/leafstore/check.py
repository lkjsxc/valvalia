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

    def delete(self, k):
        self.commands.append(f"delete {hx(k)}")
        self.rows.pop(k, None)

    def get(self, k):
        self.commands.append(f"get {hx(k)}")
        self.expected.append(hx(self.rows[k]) if k in self.rows else "?")

    def scan(self, lo=b"", hi=None):
        self.commands.append(f"scan {hx(lo)} {hx(hi) if hi is not None else '*'}")
        self.expected.extend(f"{hx(k)} {hx(v)}" for k, v in sorted(self.rows.items())
                             if k >= lo and (hi is None or k < hi))
        self.expected.append(".")


def deletions(m):
    # Collapse multiple levels, with misses interspersed.
    keys = list(m.rows)
    random.Random(991).shuffle(keys)
    for i, k in enumerate(keys):
        m.delete(k)
        m.get(k)
        if i % 41 == 0:
            m.delete(k)
            m.scan()
    m.scan()

    # Split ten records 5+5, then lend from right to left and vice versa.
    for extra, victim in [(11, 1), (0, 10)]:
        for k in [*range(1, 11), extra]:
            m.put(bytes([k]), bytes([k + 50]))
        m.delete(bytes([victim]))
        m.scan()
        for k in sorted(m.rows):
            m.delete(k)
        m.scan()

    # Delete while inserting and overwriting across separator boundaries.
    r = random.Random(440)
    for i in range(250):
        key = bytes([r.randrange(60)])
        if r.randrange(2):
            m.put(key, r.randbytes(5))
        else:
            m.delete(key)
        if i % 25 == 0:
            m.scan()
    m.scan()


def workload(through):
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
    if through >= 2:
        m.commands.insert(0, "audit")
        deletions(m)
    return m


def run(engine, model):
    command = [COMPILER, "run", str(MAIN), "--engine", engine,
               "--grant", "input", "--grant", "out"]
    data = "".join(c + "\n" for c in model.commands).encode()
    expected = "".join(c + "\n" for c in model.expected).encode()
    p = subprocess.run(command, cwd=ROOT, input=data, stdout=subprocess.PIPE, timeout=3600)
    p.check_returncode()
    if p.stdout != expected:
        pos = next((i for i, (a, b) in enumerate(zip(p.stdout, expected)) if a != b),
                   min(len(expected), len(p.stdout)))
        raise AssertionError((pos, p.stdout[pos:pos+100], expected[pos:pos+100]))
    return len(model.expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", required=True, type=int, choices=range(1, 3))
    args = parser.parse_args()
    start = time.monotonic()
    n = run(args.engine, workload(args.through))
    print(f"{args.engine} through {args.through} complete, {n} matching lines, "
          f"{time.monotonic()-start:.3f}s")


if __name__ == "__main__":
    main()
