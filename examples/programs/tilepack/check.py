"""Cumulative exact-output checks. All subprocesses have finite deadlines."""
import argparse
from contextlib import contextmanager
import oracle
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


@contextmanager
def results(scope, expected):
    """Count independent comparison groups, including any completed before failure."""
    done = []
    try:
        if not __debug__:
            raise RuntimeError("Enable Python assertions")
        yield done
        if not done or len(done) != expected:
            raise RuntimeError("Missing comparison group")
    except BaseException as error:
        print(f"{scope} failed reason={type(error).__name__} expected={expected} "
              f"completed={len(done)} groups={','.join(done)}")
        raise
    print(f"{scope} complete expected={expected} completed={len(done)} groups={','.join(done)}")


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


def file_text(frames,k=2,w=2,s=2,ahead=True):
    words,steps = schedule(frames,k,s,ahead)
    out = ["TP1",s,w,len(frames[0])//w,k,len(frames),len(words),*(v.hex() for v in words)]
    for writes,draws in steps:
        out.extend(["F",len(writes)])
        for u in writes:
            out.extend(u)
        out.append("D")
        for d in draws:
            out.extend(d)
    return " ".join(map(str,out))


def screens(frames,w,s):
    return ["".join(tile[y:y+s] for i in range(0,len(row),w)
                    for y in range(0,s*s,s) for tile in row[i:i+w]) for row in frames]


def malformed():
    good = "play TP1 2 1 1 2 1 1 00000000 F 1 0 0 D 0 0"
    for i, bad, why in [(1,"TP0","tag"),(7,"2","range"),(8,"00","length"),
                        (8,"ff000000","padding"),(8,"0g000000","hex"),(9,"W","tag"),
                        (10,"3","range"),(11,"2","range"),(12,"1","range"),(13,"F","tag"),
                        (14,"1","empty"),(14,"2","range"),(15,"4","range")]:
        words = good.split()
        words[i]=bad
        yield " ".join(words), f"err {why} {i}"
    yield good.replace("F 1 0 0","F 2 0 0 0 0"), "err duplicate 13"
    yield good.replace("F 1 0 0","F 0"), "err empty 12"
    yield good+" 0", "err extra 16"
    yield good[:-2], "err end 15"
    yield "play TP1 2 1 1 1 2 2 00000000 00000000", "err order 9"
    yield "play TP1 8 32 32 1 2", "err work 6"


def seeks(frames, k, period):
    words,steps = schedule(frames,k)
    text = file_text(frames,k)
    slots = {}
    for t,(writes,draw) in enumerate(steps):
        for j,i in writes:
            slots[j] = (words[i].hex(),t)
        pixels = screens(frames,2,2)[t]
        for start in range(0,t+1,period):
            for cell in {0,len(draw)-1}:
                j,f = draw[cell]
                v,since = slots[j]
                yield (f"seek {period} {start} {t} {cell} "+text,
                       f"from {start} at {t} slot {j} since {since} bytes {v} flip {f} pixels {pixels}")


def changed(frames, rect, w, s):
    t,x,y,rows = rect
    data = list(screens(frames,w,s)[t])
    for j,row in enumerate(rows):
        a = (y+j)*s*w+x
        data[a:a+len(row)] = row
    new = frames.copy()
    new[t] = ["".join(data[(r*s+i)*s*w+c*s+u] for i in range(s) for u in range(s))
              for r in range(len(frames[t])//w) for c in range(w)]
    return new


def edit_case(frames, rects, k=2, w=2, s=2):
    q = request("edit",frames,k,w,s)+" "+str(len(rects))
    out = "edit"
    def writes(f):
        words,steps = schedule(f,k,s)
        return [[(j,words[i]) for j,i in u] for u,_ in steps]
    for rect in rects:
        t,x,y,rows = rect
        q += f" {t} {x} {y} {len(rows[0])} {len(rows)} "+" ".join(rows)
        new = changed(frames,rect,w,s)
        size = len({canonical(p,s)[0] for p in new[t]})
        if size>k:
            out += f" reject capacity {t} {size} {k}"
            continue
        pairs = zip(writes(frames),writes(new))
        first = next((i for i,(a,b) in enumerate(pairs) if a!=b),len(new))
        frames = new
        out += f" first {first} loads {cost(schedule(new,k,s)[1])}"
    text = file_text(frames,k,w,s)
    assert oracle.decode(text)[1]==screens(frames,w,s)
    return q,out+" "+text


def batch(frames,k,w=2,s=2):
    log = ["batch"]
    for t,row in enumerate(frames):
        changes = []
        for i,p in enumerate(row):
            if t==0 or frames[t-1][i]!=p:
                data,f = canonical(p,s)
                changes.extend([i//w,i%w,data.hex(),f])
        log.extend(["frame",t,len(changes)//4,*changes])
    return " ".join(map(str,log))+" "+file_text(frames,k,w,s)


GROUPS = [MIRRORS[0],MIRRORS[0],MIRRORS[1],MIRRORS[1]]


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

    if n >= 7:
        for frames,k in TRACES:
            text = file_text(frames,k)
            yield request("file",frames,k), text
            yield "play "+text, f"pixels {cost(schedule(frames,k)[1])} "+" ".join(screens(frames,2,2))
        frames = [["3"+"0"*63,"0"*63+"3"]]
        text = file_text(frames,1,2,8)
        yield request("file",frames,1,2,8), text
        yield "play "+text, "pixels 1 "+screens(frames,2,8)[0]
        frames = solid("01","22","00")
        yield "play "+file_text(frames,ahead=False), "pixels 4 "+" ".join(screens(frames,2,2))
        yield request("file",solid("01"),1), "err capacity 0 2 1"
        yield from malformed()

    if n >= 8:
        yield from seeks(solid("01","01","22","00"),2,2)
        yield from seeks(MIRRORS,3,1)
        text = file_text(solid("01","22"))
        for args,err in [("2 1 1 0","snapshot 2"),("2 0 2 0","frame 3"),("1 0 1 2","cell 4")]:
            yield "seek "+args+" "+text,"err "+err

    if n >= 9:
        yield edit_case(solid("01","22","00"), [(2,0,0,["1111","1111"])])
        yield edit_case(solid("11","22","11","33"), [(3,0,0,["0000","0000"]), (0,1,0,["32"])])
        yield edit_case(solid("0011","2222","0011"), [(0,0,0,["2"]), (1,1,1,["31","20"])],2)
        yield edit_case(MIRRORS, [(0,0,0,["03","00"]), (0,2,0,["03","00"])],3)
        yield edit_case(solid("01","22","00"), [(0,0,0,["0011"])])
        yield request("edit",solid("01"))+" 9","err range 8"
        yield request("edit",solid("01"))+" 1 0 3 0 2 1 00","err range 12"

    if n >= 10:
        for cut in (0,1,2):
            yield request("batch",GROUPS,3)+f" {cut}", batch(GROUPS,3)
        frames = solid("010212","010210","000210")
        for cut in (1,2):
            yield request("batch",frames,3)+f" {cut}", batch(frames,3)
        yield request("batch",solid("01"),1)+" 1","err capacity 0 2 1"
        yield request("batch",solid("01"))+" 2","err range 8"

    if n >= 13:
        # Exercise the packed reflection comparison on every small word
        # and every single-bit impulse of each large plane.
        for side in (2, 8):
            row = [p for size, p in patterns() if size == side]
            expected = ["flips"]
            for p in row:
                v, f = canonical(p, side)
                expected.append(f"{v.hex()} {f} {p}")
            yield request("flip", [row], 1, 16, side), " ".join(expected)
        large = [["0" * 64, "1" * 64], ["2" * 64, "2" * 64]]
        yield edit_case(large, [(1, 7, 3, ["12", "31"])], 2, 2, 8)
        frames = solid("01","22","00")
        q,a = edit_case(frames,[(2,0,0,["1111","1111"])])
        yield q.replace("edit","history"),a.replace("first 1","first 1 write 0 old 1 0000c0c0 new 0 0000c0c0")
        yield request("why",frames)+" 1", (
            "at 1 writes 1 load 0000c0c0 into 1 slot 0 00000000 next 2 slot 1 c0c00000 never")
        yield request("why",solid("01","22","11"))+" 1", (
            "at 1 writes 1 load 0000c0c0 into 0 slot 0 00000000 never slot 1 c0c00000 next 2")
        yield "audit "+file_text(frames),"audit loads 3 minimum 3 extra 0 same"
        yield "audit "+file_text(frames,ahead=False), (
            "audit loads 4 minimum 3 extra 1 first 1 write 0 old 0 0000c0c0 new 1 0000c0c0")
        yield "audit TP1 2 1 1 1 2 1 00000000 F 1 0 0 D 0 0 F 1 0 0 D 0 0", (
            "audit loads 2 minimum 1 extra 1 first 1 write 0 old 0 00000000 new -")
        yield "audit TP1 2 1 1 2 1 1 00000000 F 1 1 0 D 1 0", (
            "audit loads 1 minimum 1 extra 0 first 0 write 0 old 1 00000000 new 0 00000000")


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
    for (q,_), row in zip(records,got.decode().splitlines()):
        if row.startswith("TP1 "):
            loads,pixels = oracle.decode(row)
            assert "".join(pixels)=="".join(q.split()[6:])
    print(f"{label} exact bytes OK")


def check(engine, n, tmp, done):
    records = list(cases(n))
    rust = tmp / "model"
    run(["rustc", "--edition=2021", "-O", HERE/"model.rs", "-o", rust])
    compare("Rust", [rust], records, tmp)
    done.append("Rust")
    source = HERE/"main.vva"
    if n>=13:
        import threaded
        import sys
        source = threaded.emit(sys.modules[__name__],tmp)
    cmd = [COMPILER, "run", source, *FLAGS, "--engine", engine, *GRANTS]
    compare(f"{engine} through={n}", cmd, records, tmp)
    done.append("records")
    if n >= 11:
        import sys
        import speed
        speed.measure(sys.modules[__name__],engine,rust)
        done.append("timing")
    if n >= 12:
        import mistakes
        mistakes.check(sys.modules[__name__],engine,tmp)
        done.append("compiler")
    if n>=13:
        threaded.check(sys.modules[__name__],engine,rust,tmp,source)
        done.append("workers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    target = HERE.parents[2] / "target"
    target.mkdir(exist_ok=True)
    groups = 2 + max(0, args.through - 10)
    with results(f"{args.engine} through={args.through}", groups) as done:
        with tempfile.TemporaryDirectory(dir=target) as td:
            check(args.engine, args.through, Path(td), done)
