"""Compare ordered transcripts, including errors, for every scheduler."""
from pathlib import Path
import re
import subprocess
import time

from oracle import Search

GRANTS = (1, 2, 4)
COUNTEREXAMPLE = "R A:R B:R C:R D:R,B,C T:R,A,B,C,D"
CHAIN = "R A:R B:A T:B"


def cases():
    g = Search(COUNTEREXAMPLE)
    singles = sorted(g.scores(1))
    assert [s[-1] for s in singles[:2]] == [(4,), (1,)]
    assert g.score((1, 4))[0] == 3
    assert min(g.scores(2)) == g.score((2, 4)) and g.score((2, 4))[0] == 2
    for slots in range(1, 5):
        for graph, script in [
            (COUNTEREXAMPLE, f"singles;rank;compare A D;compare B D;plan 1;plan 2;round {slots} 2;audit;cost;"
             "issue 2;issue 1;pass C;reply 1 2 D fail;plan 2;why A;state;causes;pending;"
             "reply 1 1 A pass;reply 1 1 B pass;plan 2;audit;cost;state;causes"),
            (CHAIN, f"round {slots} 2;audit;issue 2;reply 1 1 A skip;round {slots} 2;"
             f"audit;reply 1 2 B fail;round {slots} 2;audit;cost;restart;state;"
             "issue 2;reply 1 1 A fail;pending;reply 2 2 B pass;plan 2;"
             "reply 2 1 A fail;pending;reply 2 1 A pass;plan 2;causes"),
        ]:
            yield from equivalent(graph, slots, script)
    for script in [
        "round 2 2;hold 2 2;pass A;deliver ok;audit;cost;round 2 2;audit;cost",
        "hold 2 2;round 2 2;deliver ok;cost;hold 2 2;round 3 1;deliver ok;cost;audit",
        "plan 2;hold 2 2;restart;plan 2;deliver ok;audit;mode 3 first;plan 1;audit",
        "round 2 2;pass A;hold 2 2;deliver duplicate;audit;hold 2 2;deliver visits;"
        "audit;hold 2 2;deliver group;audit;round 2 2;audit;cost",
    ]:
        yield from equivalent(COUNTEREXAMPLE, 2, script)
    yield Search(CHAIN).case("mode 0 serial;mode 1 bad;mode 5 last;hold 0 2;deliver bad")


def equivalent(graph, slots, script):
    reference = None
    for order in ("serial", "first", "last"):
        line, output = Search(graph).case(f"mode {slots} {order};{script}")
        if reference is not None and reference != output:
            raise AssertionError("oracle depends on delivery order")
        reference = output
        yield line, output


def observe(exe, work, grant, slots):
    # Read only our child's task directory. An enumeration can span both
    # starts and exits, so this is an observation, never an admission check.
    n = 320
    line, answer = Search(COUNTEREXAMPLE).case(
        f"mode {slots} first;round {slots} 2;pass A;round {slots} 2;audit")
    src = work / "sample.in"
    dst = work / "sample.out"
    src.write_bytes((line + "\n").encode() * n)
    peak = 0
    with src.open("rb") as data, dst.open("wb") as out:
        with subprocess.Popen([exe], stdin=data, stdout=out) as proc:
            deadline = time.monotonic() + 15
            tasks = Path(f"/proc/{proc.pid}/task")
            try:
                while proc.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native thread sample")
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        break
                    time.sleep(0.0002)
                if proc.wait(timeout=1) or peak < 1:
                    raise ValueError("thread sample unavailable")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
    if dst.read_bytes() != (answer + "\n").encode() * n:
        raise ValueError("thread sample changed the answer")
    print(f"native grant={grant} slots={slots} sampled_peak={peak} matched {n}/{n}", flush=True)
    return n


def check(engine, run, compare, compiler, flags, grants, here, work, rust, widths):
    tests = list(cases())
    data, expected = (("".join(x + "\n" for x in column)).encode() for column in zip(*tests))
    (work / "threads-input.txt").write_bytes(data)
    (work / "threads-expected.txt").write_bytes(expected)
    compare("scoped-Rust", data, expected, run([rust], data))
    ir = work / "parallel.vvair"
    run([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    sites = {}
    owner = ""
    for line in ir.read_text().splitlines():
        if line.startswith('fn "'):
            owner = line.split('"')[1].split("<")[0]
        if re.fullmatch(r"@[^ ]+ par", line):
            sites[owner] = line
    for name in ("$std::task::spawn", "$std::slice::visit_chunks"):
        if name not in sites:
            raise ValueError(f"missing {name} pair in IR, found {sites}")
    print(f"paired sites {sites}", flush=True)
    count = 0
    for grant in widths:
        options = [*grants, "--grant", f"threads={grant}"]
        got = run([compiler, "run", ir, *flags, "--engine", engine, *options], data)
        compare(f"{engine}-grant-{grant}", data, expected, got)
        count += len(tests)
        if engine == "native":
            exe = work / f"revhunt-{grant}"
            run([compiler, "build", ir, *flags, *options, "-o", exe])
            for slots in (2, 4):
                count += observe(exe, work, grant, slots)
    return count
