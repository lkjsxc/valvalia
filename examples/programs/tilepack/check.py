"""Cumulative exact-output checks. All subprocesses have finite deadlines."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]



def pack(p, s):
    return bytes(sum(((int(p[y*s+x]) >> b) & 1) << (7-x) for x in range(s))
                 for b in range(2) for y in range(s))


def single(verb, s, p):
    return f"{verb} {s} 1 1 1 1 " + " ".join(p[i:i+s] for i in range(0, s*s, s))


def patterns():
    import itertools
    for digits in itertools.product("0123", repeat=4):
        yield 2, "".join(digits)
    for i in range(64):
        for bit in "12":
            yield 8, "0"*i + bit + "0"*(63-i)


def canonical(p, s):
    variants = ["".join(p[i^mask] for i in range(s*s))
                for mask in (0, s-1, s*(s-1), s*s-1)]
    return min((pack(data, s), f) for f, data in enumerate(variants))


def solid(*words):
    return [[c*4 for c in word] for word in words]


def request(op, frames, k=2, w=2, s=2):
    h = len(frames[0])//w
    rows = ["".join(tile[i:i+s] for tile in f[j:j+w])
            for f in frames for j in range(0, w*h, w) for i in range(0, s*s, s)]
    return f"{op} {s} {w} {h} {k} {len(frames)} " + " ".join(rows)


def catalog(frames, s=2):
    keys = [[canonical(tile,s) for tile in frame] for frame in frames]
    words = sorted({v for frame in keys for v, _ in frame})
    return words, [[(words.index(v),f) for v,f in frame] for frame in keys]


def describe(frames):
    words, cells = catalog(frames)
    out = ["dict", *(v.hex() for v in words)]
    for frame in cells:
        out += ["need", *sorted({i for i,_ in frame}), "cells"]
        for cell in frame:
            out.extend(cell)
    return " ".join(map(str,out))


MIRRORS = [["3000","0300","0003","0030"],["0000","1111","0030","3000"]]


def schedule(frames, k=2, s=2, ahead=True):
    words, cells = catalog(frames,s)
    required = [{i for i, _ in row} for row in cells]
    bank = [None]*k
    steps = []
    for t, needs in enumerate(required):
        writes = []
        for i in sorted(needs - set(bank)):
            if None in bank:
                slot = bank.index(None)
            elif ahead:
                def distance(j):
                    return next((u for u in range(t+1,len(required)) if bank[j] in required[u]),
                                len(required))
                slot = max((j for j in range(k) if bank[j] not in needs),key=distance)
            else:
                slot = next(j for j in range(k) if bank[j] not in needs)
            writes.append((slot,i))
            bank[slot] = i
        steps.append((writes,[(bank.index(i),f) for i,f in cells[t]]))
    return words, steps


def cost(steps):
    return sum(len(w) for w,_ in steps)


def plan_text(steps):
    out = ["loads",cost(steps)]
    for writes,draw in steps:
        out.append("load")
        for u in writes:
            out.extend(u)
        out.append("draw")
        for d in draw:
            out.extend(d)
    return " ".join(map(str,out))


TRACES = [(solid("01","22","00"),2), (solid("01","20","20","33"),2),
          (solid("0102","3032","1011"),3), (MIRRORS,3), (solid("11","11","22"),1)]


def optimum(sequence):
    import itertools
    states = [frozenset(v) for size in range(3) for v in itertools.combinations("012",size)]
    table = {frozenset(): 0}
    for i in range(0,len(sequence),2):
        demand = set(sequence[i:i+2])
        table = {new:min(v+len(new-old) for old,v in table.items())
                 for new in states if demand <= new}
    return min(table.values())


def cases(n):
    yield (HERE / "fixtures/grid.txt").read_text().strip(), "tiles 0011 3202 2233 1000"
    yield "grid 2 1 1 1 2 00 11 22 33", "tiles 0011 2233"
    yield "grid 8 1 1 1 1" + " 12301230"*8, "tiles " + "12301230"*8
    for body, error in [
        ("3", "side 1"), ("2 0", "range 2"), ("2 1 0", "range 3"),
        ("2 1 1 0", "range 4"), ("2 1 1 1 0", "range 5"),
        ("2 1 1 1 1 0", "width 6"), ("2 1 1 1 1 00", "end 7"),
        ("2 1 1 1 1 00 14", "pixel 7"), ("2 1 1 1 1 00 00 tail", "extra 8"),
        ("2 18446744073709551616", "overflow 2"), ("2 -1", "digit 2"),
        ("2 60 60 1 1", "cells 3"), ("8 32 32 1 2", "work 5"),
        ("2 32 1 64 256", "work 5"), ("2 64 1 1 256", "work 5"),
    ]:
        yield "grid " + body, "err " + error

    if n >= 2:
        for s, p in patterns():
            yield single("pack", s, p), "bytes " + pack(p,s).hex()
        for s in (2,8):
            p = "1"*(s*s)
            t = 10-s
            q = "32"*(t*t//2)
            yield single("mix",s,p) + " " + " ".join(q[i:i+t] for i in range(0,t*t,t)), (
                "bytes " + pack(p,s).hex() + " " + pack(q,t).hex())

    if n >= 3:
        for p in ("0000","3333","1212","0330","3000","0300","0030","0003","0312",
                  "3"+"0"*63, "01233321"*8):
            s = 2 if len(p)==4 else 8
            v, f = canonical(p,s)
            yield single("flip",s,p), f"flips {v.hex()} {f} {p}"

    if n >= 4:
        for frames in (MIRRORS, solid("2102","0033","0103")):
            yield request("share",frames,3), describe(frames)
        yield request("share", solid("0011","0120","3210")), "err capacity 1 3 2"
        yield request("share", solid("01"),1), "err capacity 0 2 1"

    if n >= 5:
        for frames,k in TRACES:
            yield request("lowest",frames,k), plan_text(schedule(frames,k,ahead=False)[1])

    if n >= 6:
        import itertools
        for frames,k in TRACES:
            yield request("best",frames,k), plan_text(schedule(frames,k)[1])
        sequences = ["".join(p) for size in (2,4,6) for p in itertools.product("012",repeat=size)]
        assert len(sequences)==819
        yield "tiny 819 "+" ".join(sequences), "cost "+"".join(str(optimum(p)) for p in sequences)


def run(argv, data=b""):
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, timeout=240)
    result.check_returncode()
    return result.stdout


def compare(label, cmd, records, tmp):
    assert records
    data = "".join(q+"\n" for q, _ in records).encode()
    expected = "".join(a+"\n" for _, a in records).encode()
    (tmp / "expected.txt").write_bytes(expected)
    got = run(cmd, data)
    count = got.count(b"\n")
    print(f"{label} expected={len(records)} completed={count} missing={max(0,len(records)-count)}")
    if got != expected:
        for i, (q, a) in enumerate(records):
            if got.splitlines()[i:i+1] != [a.encode()]:
                raise AssertionError((i, q[:200], a[:400], got.splitlines()[i:i+1][0][:400] if i<count else None))
        raise AssertionError("extra output or missing newline")
    print(f"{label} exact bytes OK")


def check(engine, n, tmp):
    records = list(cases(n))
    rust = tmp / "model"
    run(["rustc", "--edition=2021", "-O", HERE/"model.rs", "-o", rust])
    compare("Rust", [rust], records, tmp)
    cmd = [COMPILER, "run", HERE/"main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(f"{engine} through={n}", cmd, records, tmp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 7), required=True)
    args = parser.parse_args()
    target = HERE.parents[2] / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as td:
        check(args.engine, args.through, Path(td))
