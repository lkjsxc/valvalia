"""Run from the repository root with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess

from oracle import Trace

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[2] / "target" / "linebounce"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def grants(threads):
    return ["--grant", "input", "--grant", "out", "--grant", f"threads={threads}"]


def run(cmd, data=b""):
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=45)
    if p.returncode or p.stderr:
        raise RuntimeError(f"{cmd} exited {p.returncode}\n{p.stderr.decode()[:2000]}")
    return p.stdout


def suite(stage):
    fixtures = ROOT / "fixtures"
    data = (fixtures / "basic.in").read_text()
    expected = (fixtures / "basic.out").read_text()
    number = data.count("\n")
    more = [
        ("", 1, "width"), ("1", 2, "cores"), ("1 0", 3, "cores"),
        ("1 9 x=1 |", 3, "cores"), ("1 1 |", 5, "fields"),
        ("1 1 x=0", 8, "separator"), ("1 1 x |", 5, "field"),
        ("1 1 X=2 |", 5, "name"), ("1 1 x=1000001 |", 5, "offset"),
        ("1  1  x=+1 |", 7, "offset"), ("1 1 x=0 | Rx", 11, "core"),
        ("1 1 x=0 |" + " 0Rx" * 1025, 4107, "events"),
    ]
    if stage >= 9:
        more.extend([("2 2 x=0 | @0,2,0,0,0", 11, "plan"), ("2 2 x=0 | @2,1,2,0,0", 11, "plan")])
    if stage >= 10:
        more.extend([("2 2 x=0 | ~2 0Rx", 11, "cut"), ("2 2 x=0 | ~-1", 11, "cut")])
    for line, column, error in more:
        number += 1
        data += line + "\n"
        expected += f"error {number} {column} {error}\n"
    for t in cases(stage):
        number += 1
        data += t.source() + "\n"
        expected += t.answer(number)
    return number, data.encode(), expected.encode()


def cases(stage):
    yield Trace(((7, "R", 1),), 1_000_000, 8, (999999, 1000000))
    if stage >= 2:
        yield Trace(((0, "R", 0), (0, "R", 1), (1, "R", 1)))
        yield Trace(((1, "W", 0), (0, "R", 1), (1, "R", 1), (0, "R", 0)))
    if stage >= 3:
        yield Trace(((0,"W",0), (1,"W",1), (1,"W",0), (0,"R",1), (2,"R",0),
                     (1,"W",0), (0,"R",0)), cores=3)
    if stage >= 4:
        yield from controls()
        yield Trace(((0, "R", 0), (1, "R", 1), (2, "W", 0), (0, "R", 1),
                     (2, "W", 0)), cores=3)
    if stage >= 5:
        yield Trace(((1,"W",1),(0,"W",0),(1,"R",1),(0,"W",0)), offsets=(12,13))
        yield Trace(((1,"R",0),(1,"W",0),(0,"R",0)), offsets=(100,2))
    if stage >= 6:
        yield Trace(((0,"W",0), (0,"R",0), (1,"R",1), (0,"R",0), (0,"R",1),
                     (0,"R",1), (1,"W",0)))
    if stage >= 7:
        events = ((0,"W",0),(1,"R",1),(2,"W",0),(2,"W",1),(0,"W",1),(1,"R",1))
        for cut in range(len(events) + 1):
            yield Trace(events[:cut], cores=3)
    if stage >= 8:
        yield Trace(((0,"W",0),(1,"R",1),(2,"W",2),(0,"R",1),
                     (2,"W",0),(1,"W",1)), cores=3, offsets=(50,51,90), names=("a","b","c"))
    if stage >= 9:
        for plan in [(2,1,1,1,1), (4,2,0,0,1)]:
            yield Trace(((0,"W",0),(1,"R",1),(2,"W",1),(0,"R",1)), cores=3, plan=plan)
    if stage >= 10:
        events = ((0,"W",0),(1,"R",1),(1,"R",0),(2,"W",0),(0,"R",1))
        for cut in range(len(events) + 1):
            yield Trace(events, cores=3, plan=(3,3,1,cut % 2,0), cut=cut)
            yield Trace(events[:cut], cores=3, cut=cut)
        yield Trace(((0,"W",0),))
        yield Trace(((0,"R",0),))
    if stage >= 11:
        from speed import workloads
        yield from workloads()
    if stage >= 13:
        events = ((0, "W", 0), (1, "R", 1), (2, "W", 2), (0, "R", 1),
                  (2, "W", 0), (1, "W", 1), (1, "R", 2))
        for slots in range(1, 5):
            for reverse in range(2):
                plan = (slots, 3 if reverse else 1, slots - 1 if reverse else 0,
                        reverse, int(slots == 2 and reverse == 1))
                yield Trace(events, cores=3, offsets=(8, 9, 12), names=("a", "b", "c"),
                            plan=plan, cut=2 if reverse else None)


def controls():
    ops = ((0, "R", 0), (0, "R", 1), (1, "W", 0))
    yield Trace(ops)
    yield Trace(ops[1:])
    yield Trace(ops, offsets=(0, 2))


def compare(tag, got, expected):
    if got != expected:
        for n, (x, y) in enumerate(zip(got.splitlines(True), expected.splitlines(True)), 1):
            if x != y:
                raise AssertionError(f"{tag} line {n} got {x!r}, expected {y!r}")
        raise AssertionError(f"{tag} size {len(got)}, expected {len(expected)}")


def mutation(engine, threads):
    import shutil
    scratch = WORK / "mutant"
    scratch.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "fixtures", scratch / "fixtures", dirs_exist_ok=True)
    for path in ROOT.glob("*.vva"):
        shutil.copy(path, scratch)
    subject = scratch / "sharing.vva"
    source = subject.read_text()
    key = "let shared = same.is_some();"
    assert source.count(key) == 1
    subject.write_text(source.replace(key, "let shared = last.field == written;"))
    data = (ROOT / "fixtures" / "sharing.in").read_bytes()
    assert data == "".join(t.source() + "\n" for t in controls()).encode()
    expected = "".join(t.answer(i) for i, t in enumerate(controls(), 1)).encode()
    wrong = b"lost 0 2 0 1 0 0 true 0 1 1"
    assert expected.count(wrong) == 1
    for root in [ROOT, scratch]:
        got = run([V, "run", root / "main.vva", *FLAGS, "--engine", engine, *grants(threads)], data)
        if root == ROOT:
            compare("control", got, expected)
        else:
            try:
                compare("mutant", got, expected)
            except AssertionError as error:
                # The decision also feeds the three totals for the writer,
                # the written word and the directed pair in layout 0.
                changed = expected.replace(wrong, wrong.replace(b"true", b"false"))
                for prefix in [b"core 0 1 0 1 0", b"word 0 0 0 2 0", b"pair 0 1 0 0"]:
                    before = prefix + b" 1 0\n"
                    assert before in changed
                    changed = changed.replace(before, prefix + b" 0 1\n", 1)
                compare("specific difference", got, changed)
                print("unchanged oracle rejected", error)
                print("Only this class and its three totals changed. Both controls agreed.")
            else:
                raise AssertionError("last-word change survived")


def check(engine, stage, threads, replay_only):
    WORK.mkdir(parents=True, exist_ok=True)
    count, data, expected = suite(stage)
    (WORK / "cases.in").write_bytes(data)
    (WORK / "cases.out").write_bytes(expected)
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", ROOT / "reference.rs", "-o", rust])
    compare("rust", run([rust], data), expected)
    command = [V, "run", ROOT / "main.vva", *FLAGS, "--engine", engine, *grants(threads)]
    compare(engine, run(command, data), expected)
    if stage >= 12 and not replay_only:
        from witness import check_rust
        check_rust(ROOT, WORK)
        verdict = run([V, "test", ROOT / "mistakes", "--jobs", "1", "--engine", engine, *FLAGS])
        assert b"12 cases, 12 route checks, 0 pending" in verdict, verdict
        print(verdict.decode().strip())
    print(f"{'replay' if replay_only else 'complete'} through {stage} {engine} threads={threads}"
          f" + Rust {count}/{count} traces {len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--threads", type=int, choices=[1, 2, 4], default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--mutation", action="store_true")
    mode.add_argument("--replay-only", action="store_true",
                      help="repeat all trace checks without repeating compiler controls")
    args = parser.parse_args()
    if args.mutation:
        mutation(args.engine, args.threads)
    else:
        check(args.engine, args.through, args.threads, args.replay_only)
