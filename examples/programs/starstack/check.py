"""Batch independent synthetic observations and compare the complete text."""
import argparse
from dataclasses import dataclass, replace
from itertools import product
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
WORK = Path("target/starstack").resolve()
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


@dataclass
class Sky:
    w: int
    h: int
    frames: list
    darks: list = None
    radius: int = 0
    window: int = 2
    tolerance: int = 255
    x: int = 0
    y: int = 0
    slots: int = 1
    reverse: int = 0
    fault: int = 0
    pause: int = 0

    def __post_init__(self):
        if self.darks is None:
            self.darks = [[0] * (self.w * self.h) for _ in range(3)]
        assert len(self.darks) == 3
        assert all(len(g) == self.w*self.h for g in self.darks+self.frames)

    def header(self):
        return [self.w, self.h, self.radius, self.window, self.tolerance, len(self.frames)]

    def encode(self, mode):
        words = [mode, *self.header(), self.x, self.y, self.slots, self.reverse,
                 self.fault, self.pause]
        for g in self.darks+self.frames:
            words.extend(g)
        return " ".join(map(str, words))


def oracle(s, mode):
    if mode >= 2:
        from statistics import median
        dark = list(map(median, zip(*s.darks)))
        signal = [[max(0, v-b) for v, b in zip(g, dark)] for g in s.frames]
        if mode >= 3:
            return observe(s, mode, dark, signal)
        lines = [f"background {dark}"]
        lines += [f"signal {i} {g}" for i, g in enumerate(signal)]
        return "\n".join(lines)
    lines = ["grid " + " ".join(map(str, s.header()))]
    lines += [f"dark {i} {g}" for i, g in enumerate(s.darks)]
    lines += [f"raw {i} {g}" for i, g in enumerate(s.frames)]
    return "\n".join(lines)


def candidates(s, first, frame):
    # Project sensor samples onto fixed reference coordinates.
    r = s.radius
    fixed = {(i%s.w, i//s.w): v for i,v in enumerate(first)
             if r <= i%s.w < s.w-r and r <= i//s.w < s.h-r}
    scores = []
    for dx, dy in product(range(r, -r-1, -1), repeat=2):
        projected = {(i%s.w-dx, i//s.w-dy): v for i,v in enumerate(frame)}
        score = sum(abs(projected[pos]-v) for pos,v in fixed.items())
        scores.append((score, abs(dx)+abs(dy), dy, dx))
    return scores


def observe(s, mode, dark, signal):
    lines = []
    shifts = []
    for i, frame in enumerate(signal):
        scores = candidates(s, signal[0], frame) if i else [(0,0,0,0)]
        if mode == 8 and i:
            ordered = sorted(scores, key=lambda choice: choice[2:])
            for slot in range(s.slots):
                choices = ordered[slot::s.slots]
                if choices:
                    v,_,b,a = min(choices)
                    lines.append(f"group {i} {slot} {a} {b} {v}")
                else:
                    lines.append(f"group {i} {slot} idle")
        score, _, dy, dx = min(scores)
        if s.fault and i == {7:s.window, 8:2}.get(s.fault, 1):
            phase = "search" if s.fault in (1,8,10,11) else "stack"
            code = "ok rows missing winner run frame phase departure frame rows phase run".split()[s.fault]
            lines.append(f"retry {i} {phase} {s.slots-1} {code}")
        lines.append(f"shift {i} {dx} {dy} {score}")
        if mode == 3:
            continue
        shifts.append((dx,dy))
        if mode == 4 or mode >= 9:
            mapped = {(k%s.w-dx, k//s.w-dy): k for k in range(len(frame))}
            for y,x in product(range(s.h), range(s.w)):
                j = mapped.get((x,y))
                value = "-" if j is None else f"{j%s.w} {j//s.w} {frame[j]}"
                lines.append(f"source {i} {x} {y} {value}")
        if mode >= 5:
            for y,x in product(range(s.h), range(s.w)):
                readings = {}
                for n in range(max(0, i-s.window+1), i+1):
                    u,v = shifts[n]
                    if 0 <= x+u < s.w and 0 <= y+v < s.h:
                        j = (y+v)*s.w + x+u
                        readings[n] = (j, max(0, s.frames[n][j]-dark[j]))
                result, rejected = combine(s, readings)
                lines.append(f"pixel {i} {x} {y} {result} {rejected}")
                if mode >= 7 and (x,y) == (s.x,s.y):
                    for n in range(max(0, i-s.window+1), i+1):
                        reason = "- absent"
                        if n in readings:
                            j,v = readings[n]
                            decision = "reject" if n in rejected else "keep"
                            reason = f"{j%s.w} {j//s.w} {s.frames[n][j]} {dark[j]} {v} {decision}"
                        lines.append(f"audit {i} {n} {reason}")

    return "\n".join(lines)


def combine(s, readings):
    if not readings:
        return "- 0 0", []
    values = [v for _,v in readings.values()]
    middle = next(b for b in range(256)
                  if 2*sum(v <= b for v in values) >= len(values))
    reject = [n for n,(_,v) in readings.items() if abs(v-middle) > s.tolerance]
    keep = [v for n,(_,v) in readings.items() if n not in reject]
    return f"{sum(keep)//len(keep)} {len(values)} {len(keep)}", reject


def invalid():
    base = Sky(1, 1, [[255]]).encode(1).split()
    for i, value, why in [(1,0,"range"), (2,65,"range"), (3,1,"interior"),
                          (3,-1,"digit"), (4,0,"range"), (4,65,"range"),
                          (5,256,"range"), (6,0,"range"), (6,65,"range"),
                          (7,1,"range"), (8,1,"range"), (9,5,"range"),
                          (13,256,"range"), (16,"x","digit")]:
        fields = base.copy()
        fields[i] = str(value)
        yield " ".join(fields), f"error {i} {why}"
    yield "1 64 64 8 1 0 64 0 0 1 0 0 0", "error 6 work"
    yield " ".join(base[:-1]), "error 16 short"
    yield " ".join(base+["1"]), "error 17 extra"
    yield "", "error 0 short"


def cases(through):
    s = Sky(3, 1, [[0,20,255],[3,21,100]], [[0,1,2],[1,2,3],[2,3,4]],
            tolerance=8, x=1)
    row = (HERE/"fixtures/row.txt").read_text().strip()
    assert row == s.encode(1)
    yield row, oracle(s, 1)
    yield from invalid()
    yield s.encode(1).replace(" ", "  "), oracle(s, 1)

    if through >= 2:
        for sky in [s, sensor()]:
            yield sky.encode(2), oracle(sky, 2)

    if through >= 3:
        for sky in shifts():
            yield sky.encode(3), oracle(sky, 3)

    if through >= 4:
        for sky in borders():
            yield sky.encode(4), oracle(sky, 4)

    if through >= 5:
        for sky in windows():
            yield sky.encode(5), oracle(sky, 5)
        # Mode 6 runs the rolling and rebuilding algorithms on each arrival.
        mode = min(through, 6)
        for sky in exhaustive():
            yield sky.encode(mode), oracle(sky, mode)
    if through >= 6:
        for sky in windows():
            yield sky.encode(6), oracle(sky, 6)

    if through >= 7:
        assert (HERE/"fixtures/star.txt").read_text().strip() == drift().encode(7)
        for sky in inspect_cases():
            yield sky.encode(7), oracle(sky, 7)

    if through >= 8:
        for sky in grouped():
            yield sky.encode(8), oracle(sky, 8)

    if through >= 9:
        for sky in band_cases():
            yield sky.encode(9), oracle(sky, 9)

    if through >= 10:
        for sky in retry_cases():
            yield sky.encode(10), oracle(sky, 10)
        yield replace(sensor(), fault=1).encode(10), "error 11 scenario"
    if through >= 13:
        for mode in (11,12):
            yield s.encode(mode), "error 0 mode"
        yield replace(s, pause=3).encode(13), "error 12 range"
        yield replace(s, fault=7).encode(13), "error 11 scenario"


def retry_cases():
    sky = Sky(3,5,[point(i,15) for i in (7,10,6,4)], radius=1, slots=2,
              window=2, x=2, y=4, reverse=1)
    for boundary in range(len(sky.frames)+1):
        yield replace(sky, pause=boundary)
    for fault in range(1,12):
        yield replace(sky, fault=fault, pause=2)
    # Evict the first shifted layer as well, with one active exposure.
    yield replace(sky, window=1, fault=7, slots=3)


def band_cases():
    yield replace(drift(), slots=2, window=2, reverse=1)
    # The last one-row band sees no sensor row for dy=1.
    yield Sky(3,3,[point(4),point(7),point(1),point(8)], radius=1,
              slots=3, window=1, x=1, y=2)
    yield Sky(1,1,[[0],[1],[0]], slots=4, window=2)
    yield Sky(3,3,[point(4),point(8),point(5)], slots=2, window=6, radius=1)


def grouped():
    tied = list(shifts())[2]
    for slots in range(1,5):
        yield replace(tied, slots=slots, reverse=slots%2)
    yield Sky(1,3,[[4,5,6]]*2, slots=4, reverse=1)
    yield replace(drift(), slots=3)


def drift():
    # A strong anchor determines translation even on the speck frame.
    base = [(k*7) % 12 for k in range(25)]
    frames = []
    for dx,dy,value in [(0,0,30), (1,0,30), (-1,1,180), (1,-1,35), (0,1,36)]:
        grid = base.copy()
        for x,y,v in [(1,1,210), (3,3,200), (2,2,value)]:
            grid[(y+dy)*5+x+dx] += v
        frames.append(grid)
    return Sky(5,5,frames,[base]*3, radius=1, window=5, tolerance=5, x=2,y=2)


def inspect_cases():
    sky = drift()
    yield sky
    yield replace(sky, x=0, y=0, window=1)
    yield replace(sky, x=1, y=1, window=2)
    yield Sky(1,1,[[10],[10],[15],[16],[5],[4]], window=6, tolerance=5)
    yield from list(borders())[-2:]


def windows():
    yield from borders()
    yield Sky(3, 3, [point(4), point(0), point(8)], radius=1, window=1)
    yield Sky(1, 1, [[6],[9],[0],[8],[200]], window=8, tolerance=2)
    yield Sky(1, 1, [[v] for v in (63,64,127,128,191,192,255,255,0)], window=3)
    yield Sky(1, 1, [[v] for v in reversed(range(64))], window=64, tolerance=8)


def exhaustive():
    for seq in product((0,1,255), repeat=4):
        for w,t in product((1,2,3), (0,1,255)):
            yield Sky(1, 1, [[v] for v in seq], window=w, tolerance=t)


def borders():
    yield from shifts()
    yield Sky(3, 3, [[10]*9, [10]*9], radius=1)
    for pos in (5, 4):
        yield Sky(3, 3, [[10]*9, point(pos, value=10)], radius=1, x=2, y=1)


def point(i, size=9, value=120):
    return [value if j == i else 0 for j in range(size)]


def shifts():
    yield sensor()
    yield Sky(3, 3, [point(4)] + [point(i) for i in range(9)], radius=1)
    yield Sky(3, 3, [point(4), [0,120,0,120,0,120,0,120,0],
                     [0,0,0,120,0,120,0,0,0]], radius=1)
    yield Sky(6, 5, [[255]*30, [0]*30, point(18, 30)], radius=2)
    yield Sky(4, 3, [list(range(12)), list(reversed(range(12)))])


def sensor():
    return Sky(3, 3, [[6,0,253,0,240,0,0,1,0], [0,0,253,0,210,60,0,0,0]],
               [[0,0,253,0,210,b,0,0,0] for b in (2,255,2)], radius=1)


def run(cmd, data=b"", timeout=600):
    p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=timeout, check=True)
    return p.stdout


def compare(name, output, pairs):
    blocks = output.decode().split(".\n")
    if blocks.pop() != "" or len(blocks) != len(pairs):
        raise AssertionError((name, "framing", len(blocks), len(pairs)))
    for i, (got, (req, want)) in enumerate(zip(blocks, pairs)):
        if got != want + "\n":
            from difflib import unified_diff
            delta = unified_diff(want.splitlines(), got.splitlines(), n=1)
            raise AssertionError(f"{name} request {i} {req[:140]}\n" + "\n".join(delta)[:1200])


def mutation(engine):
    import shutil
    scratch = WORK / "mutant"
    scratch.mkdir(parents=True, exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    path = scratch / "coverage.vva"
    code = path.read_text()
    old = "let sensor = locate(p, pixel, shift)?;"
    new = """let Some(sensor) = locate(p, pixel, shift) else {
            return Some(Reading { sensor: 0, raw: 0, dark: 0, value: 0 });
        };"""
    assert code.count(old) == 1
    path.write_text(code.replace(old, new))
    skies = list(borders())[-2:]
    pairs = [(s.encode(5), oracle(s, 5)) for s in skies]
    data = "".join(r+"\n" for r,_ in pairs).encode()
    cmd = ["--engine", engine, *FLAGS, *GRANTS]
    good = run([V, "run", HERE/"main.vva", *cmd], data)
    compare("correct", good, pairs)
    changed = run([V, "run", scratch/"main.vva", *cmd], data)
    try:
        compare("mutated", changed, pairs)
    except AssertionError:
        pass
    else:
        raise AssertionError("missing-as-zero survived")
    wrong = pairs[0][1]
    for y in range(3):
        wrong = wrong.replace(f"pixel 1 2 {y} 10 1 1 []", f"pixel 1 2 {y} 5 2 2 []")
    compare("exact changed edge", changed, [(pairs[0][0], wrong), pairs[1]])
    assert "shift 1 1 0 0" in wrong and "pixel 1 2 1 5 2 2 []" in wrong
    assert "shift 1 0 0 0" in pairs[1][1] and "pixel 1 2 1 5 2 2 []" in pairs[1][1]
    print(f"{engine} mutant complete 2/2 at (2,1) shift 1,0 gives 10 1 1 -> 5 2 2, shift 0,0 both 5 2 2")


def workload():
    for w in (2,12):
        base = drift()
        moving = (base.frames[:2] + base.frames[3:])*3
        speck = [[0]*25 for _ in range(12)]
        speck[7][6] = 255
        yield "blank", Sky(5,5,[[0]*25]*12, radius=1, window=w, tolerance=5)
        yield "drift", replace(base, frames=moving, window=w)
        yield "noise", Sky(5,5,speck, radius=1, window=w, tolerance=5)


def kernel_answer(s):
    from statistics import median
    dark = list(map(median, zip(*s.darks)))
    signal = [[max(0,v-b) for v,b in zip(g,dark)] for g in s.frames]
    lines = []
    layers = []
    peak = evidence = terms = 0
    area = s.w*s.h
    for i, frame in enumerate(signal):
        scores = candidates(s,signal[0],frame)
        if i:
            terms += len(scores)*(s.w-2*s.radius)*(s.h-2*s.radius)
        score,_,dy,dx = min(scores)
        lines.append(f"shift {i} {dx} {dy} {score}")
        layers.append({(k%s.w-dx,k//s.w-dy): v for k,v in enumerate(frame)})
        active = layers[-s.window:]
        resident = 0
        for y,x in product(range(s.h),range(s.w)):
            values = [a[x,y] for a in active if (x,y) in a]
            resident += len(values)
            mid = next(b for b in range(256)
                       if 2*sum(v <= b for v in values) >= len(values))
            kept = [v for v in values if abs(v-mid) <= s.tolerance]
            lines.append(f"sample {mid} {len(values)} {len(kept)} {sum(kept)}")
        peak = max(peak, resident)
        evidence = max(evidence, len(active)*(24+area) + 11*resident)
    return [f"work {terms} {peak} {296*area} {evidence}", *lines]


def measure(engine, rust):
    import socket
    skies = list(workload())
    data = "".join(s.encode(6)+"\n" for _,s in skies).encode()
    expected = [kernel_answer(s) for _,s in skies]
    cmds = [("Rust", [rust, "--bench"]),
            (engine, [V,"run",HERE/"measure.vva", *FLAGS, "--engine", engine,
                      *GRANTS, "--grant", "clock"])]
    results = []
    for name, cmd in cmds:
        blocks = run(cmd, data).decode().split(".\n")
        assert blocks.pop() == "" and len(blocks) == len(skies)
        for (scene,s), want, block in zip(skies, expected, blocks):
            *body, times = block.splitlines()
            assert body == want, (name, scene, s.window, body[:4], want[:4])
            unit, *ns = times.split()
            assert unit == "ns" and len(ns) == 3 and min(map(int, ns)) > 0
            results.append(" ".join([name, scene, str(s.window), *want[0].split()[1:], *ns]))
    print("host", socket.gethostname())
    print("engine scene W terms resident hist_B audit_B align_ns sort_ns roll_ns")
    print("\n".join(results))
    print(f"timing complete {len(results)}/{2*len(skies)} matched kernel runs")


def parallel_cases():
    ties = list(shifts())[2]
    cross = list(band_cases())[1]
    retry = next(retry_cases())
    uniform = Sky(3,3,[[9]*9]*2, radius=1)
    sample = replace(drift(), window=2, pause=2, slots=2, reverse=1, fault=7)
    assert (HERE/"fixtures/parallel.txt").read_text().strip() == sample.encode(13)
    yield sample, oracle(sample, 13)
    for slots in range(1,5):
        for reverse in (0,1):
            for scene in [ties, uniform, cross, replace(drift(), window=2, pause=2)]:
                s = replace(scene, slots=slots, reverse=reverse)
                yield s, oracle(s, 13)
        # Idle candidates, empty bands and a window longer than the sequence.
        idle = Sky(1,1,[[7],[7],[0]], window=5, slots=slots, reverse=1)
        yield idle, oracle(idle, 13)
        for fault in range(1,12):
            s = replace(retry, slots=slots, reverse=fault%2, fault=fault, pause=2)
            yield s, oracle(s, 13)


def check(engine, through, only_time=False):
    WORK.mkdir(parents=True, exist_ok=True)
    pairs = list(cases(through))
    data = "".join(line+"\n" for line, _ in pairs).encode()
    rust = WORK/"reference"
    run(["rustc", "--edition=2021", "-O", HERE/"reference.rs", "-o", rust])
    if only_time:
        measure(engine, rust)
        return
    compare("Rust", run([rust], data), pairs)
    program = HERE/"main.vva"
    if through >= 13:
        program = WORK/"stack.vvair"
        run([V, "ir", HERE/"main.vva", *FLAGS, "-o", program])
    cmd = [V, "run", program, *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(cmd, data), pairs)
    if through >= 11:
        measure(engine, rust)
    if through >= 12:
        import refusals
        refusals.check(engine, V, FLAGS, WORK)
    if through >= 13:
        import parallel
        parallel.compare_runs(engine, program, list(parallel_cases()), V, FLAGS,
                              GRANTS, rust, run, compare)
    print(f"{engine} through {through} complete {len(pairs)}/{len(pairs)} requests vs Python and Rust")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("run without -O so all comparisons are enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1,14), required=True)
    parser.add_argument("--mutant", action="store_true")
    parser.add_argument("--timing", action="store_true")
    args = parser.parse_args()
    if args.mutant:
        WORK.mkdir(parents=True, exist_ok=True)
        mutation(args.engine)
    else:
        check(args.engine, args.through, args.timing)
