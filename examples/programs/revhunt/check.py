"""Batch independent expected transcripts before executing either candidate."""
from oracle import Search, graphs
import argparse
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target" / "revhunt"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def fixture(name):
    return tuple((HERE / "fixtures" / f"{name}.txt").read_text().splitlines())


def chain(n):
    return "R" + "".join(f" {i}:{i-1 if i>1 else 'R'}" for i in range(1, n))


def cases(stage, part):
    if part == "searches":
        if stage >= 7:
            from oracle import exhaustive
            yield from exhaustive()
        return
    yield fixture("graph")
    yield "r tip:r|graph", "graph 0=r() 1=tip(0 )"
    for text, error in [
        ("", "0 short"), ("r", "1 short"), ("r t", "1 root"),
        ("r t:r r:t", "2 duplicate"), ("r r:r", "1 duplicate"),
        ("r a:b b:r t:a,b", "1 parent"), ("r t:t", "1 parent"),
        ("r t:r,r", "1 repeated"), ("r a:r t:r", "1 sink"),
        ("r t:r:", "1 syntax"), ("r t:", "1 syntax"),
        ("r t:r,", "1 parent"), ("r $:r", "1 name"),
        ("r " + "a"*25 + ":r", "1 name"), (chain(33), "32 size"),
        (chain(13) + " t:R," + ",".join(map(str, range(1, 13))), "13 fan-in"),
    ]:
        yield text + "|graph", "error " + error
    yield "r t:r", "error 0 separator"
    yield "r t:r|" + "x"*16384, "error 0 length"
    yield "r t:r|" + ";".join(["graph"]*97), "error 97 commands"
    yield "r t:r|bad", "reject 1 command"
    if stage >= 2:
        for graph in [*graphs(), chain(32), "R T:R", "R A:R B:A C:A T:C,B"]:
            yield Search(graph).case("causes")

    if stage >= 3:
        yield fixture("skip")
        yield fixture("pass")
        for graph in graphs():
            for script in ["state;skip A;state;pass A;state;pass B;fail C;state;causes",
                           "pass C;state;fail A;state;fail B;state",
                           "fail A;fail B;state;skip B;state;fail R;pass T;pass Z;state"]:
                yield Search(graph).case(script)

    if stage >= 4:
        for graph in graphs():
            yield Search(graph).case("singles;pass A;singles;fail C;singles")
        yield Search("R A:R B:R C:B D:A,B T:C,D").case("fail D;singles")

    if stage >= 5:
        for graph in [*graphs(), chain(8)]:
            yield Search(graph).case("rank;skip " + graph.split()[1].split(":")[0] + ";rank")

    if stage >= 6:
        for graph in graphs():
            yield Search(graph).case("plan 1;plan 2;skip A;plan 2;skip B;skip C;plan 1")
        yield Search("R A:R B:A T:B").case("skip A;fail B;plan 2")
        yield Search("R A:R B:A T:B").case("pass A;fail B;plan 2")
        yield Search("R A:R B:R C:A,B D:R T:C,D").case("fail C;skip A;skip B;plan 2")
        yield Search(chain(12)).case("plan 1;plan 2")

    if stage >= 7:
        if part != "scripts":
            from oracle import exhaustive
            yield from exhaustive()
        yield "R A:R T:A|play 2 first bad", "reject tape"
        yield "R A:R T:A|play 1 last x", "reject tape"
        for graph in graphs():
            yield Search(graph).case("issue 2;pending;plan 2;state")
        g = "R A:R B:A T:B"
        yield Search(g).case("issue 2;reply 2 1 A pass;reply 1 3 B fail;reply 1 1 B skip;"
                             "reply 1 1 A bad;reply +1 1 A pass;issue 1;pass B;pending;state;"
                             "reply 1 2 B pass;plan 2;reply 1 1 A fail;pending;state;"
                             "reply 1 1 A pass;reply 1 1 A pass;pending;plan 2;issue 2")

    if stage >= 8:
        for graph in graphs():
            yield Search(graph).case("issue 2;restart;state;pending;causes;plan 2;issue 2;"
                                     "reply 1 1 A fail;pending;skip B;restart;state;plan 1")
        yield Search("R A:R B:A T:B").case(
            "issue 2;reply 1 2 B skip;restart;state;plan 2;issue 2;reply 1 1 A fail;"
            "reply 2 1 B fail;pending;reply 2 1 A skip;reply 2 1 A pass;pending;"
            "reply 2 2 B fail;state;plan 2;restart;causes;issue 2;reply 2 2 B skip;pending")

    if stage >= 9:
        for i, graph in enumerate(graphs()):
            width = 1 + i % 4
            cmd = f"round {width} 2;audit"
            yield Search(graph).case(f"{cmd};pass A;{cmd};skip C;{cmd};round 2 1;audit")
        yield Search("R A:R B:A T:B").case("round 4 2;issue 2;reply 1 1 A skip;round 4 2;"
                                             "reply 1 2 B fail;round 4 2;audit;restart;audit")
        yield "R T:R|round 5 1;round 2 0", "reject layout / reject layout"
        yield Search("R T:R").case("round 4 2;audit")

    if stage >= 10:
        graph = "R A:R B:R C:R D:R T:A,B,C,D"
        for script in [
            "round 2 2;hold 2 2;pass D;plan 2;deliver ok;audit;round 2 2;state;audit",
            "hold 2 2;hold 1 1;skip C;deliver ok;deliver ok;hold 2 2;deliver ok;audit",
            "issue 2;hold 2 2;reply 1 1 A pass;deliver ok;pending;reply 1 2 B fail;state",
            "hold 3 1;restart;deliver ok;audit;round 3 1",
            "round 2 2;hold 2 2;pass Z;deliver ok;audit;hold 2 2;deliver bad;deliver ok",
        ]:
            yield Search(graph).case(script)
        for fault in ("slot", "version", "missing", "count", "group", "size"):
            yield Search(graph).case(f"round 2 2;audit;pass D;hold 2 2;deliver {fault};audit;"
                                     "round 2 2;audit;state")

    if stage >= 11:
        from speed import WORKLOADS
        for graph in WORKLOADS.values():
            yield Search(graph).case("cost;round 1 2;cost;pass A;hold 1 2;deliver ok;cost;"
                                     "pass B;round 1 2;cost;skip C;round 1 2;cost;restart;cost")

    if stage >= 13:
        from threads import COUNTEREXAMPLE
        yield fixture("counterexample")
        yield Search("R A:R B:A T:B").case(
            "outlook 1;issue 2;outlook 1;pending;state;reply 1 2 B fail;outlook 2;pending;"
            "reply 1 1 A skip;state;outlook 2;plan 2")
        yield Search(COUNTEREXAMPLE).case(
            "mode 2 last;issue 2;state;audit;outlook 2;state;audit;reply 1 1 B skip;"
            "outlook 1;reply 1 2 D pass;state;plan 2")
        yield Search("R A:R B:A C:A T:B,C").case("skip A;fail B;fail C;why A;plan 2")
        yield Search(COUNTEREXAMPLE).case(
            "why R;why C;why T;why Z;skip B;pass D;why D;why B;why A;why T;fail A;why T;state")
        yield Search(COUNTEREXAMPLE).case(
            "issue 2;compare B D;reply 1 2 D fail;why A;reply 1 1 B pass;why B;why C;"
            "compare C D;compare C R;compare C T;compare A C;compare A A;compare A Z;state")
        for graph in graphs():
            yield Search(graph).case(
                "compare A C;compare B C;skip A;why A;fail C;why A;why B;why C;why T;state")
        yield Search("R A:R B:A C:A D:B,C T:D").case(
            "why A;pass D;why A;why B;why C;why D;why T;compare A B;causes")
        yield Search("R A:R B:R C:A,B D:R T:C,D").case(
            "pass A;fail C;why A;why B;why D;why T;skip B;why B;plan 1;state")
        yield "R T:R|graph x x x x x; ;reply 0 1234567890 x fail", (
            "reject 1 command / reject 2 command / reject number")


def run(cmd, data=b"", timeout=300):
    result = subprocess.run(cmd, cwd=ROOT, input=data, stdout=subprocess.PIPE,
                            timeout=timeout, check=True)
    return result.stdout


def compare(name, data, expected, observed):
    (WORK / f"{name}.out").write_bytes(observed)
    rows = expected.splitlines(keepends=True)
    actual = observed.splitlines(keepends=True)
    for i, (want, got) in enumerate(zip(rows, actual)):
        if want != got:
            j = next((k for k, (a, b) in enumerate(zip(want, got)) if a != b),
                     min(len(want), len(got)))
            raise ValueError(f"{name} case {i+1} byte {j} {data.splitlines()[i][:300]!r}"
                             f" expected {want[j:j+150]!r} got {got[j:j+150]!r}")
    if not rows or expected != observed:
        raise ValueError(f"{name} expected {len(rows)} rows got {len(actual)}")
    print(f"{name} {len(rows)}/{len(rows)} matched", flush=True)


def core(engine, stage, rust, part):
    WORK.mkdir(parents=True, exist_ok=True)
    tests = list(cases(stage, part))
    if not tests:
        raise ValueError("no transcript cases")
    data, expected = (("".join(x + "\n" for x in column)).encode() for column in zip(*tests))
    (WORK / "input.txt").write_bytes(data)
    (WORK / "expected.txt").write_bytes(expected)
    compare("Rust", data, expected, run([rust], data))
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    cmd.extend(["--grant", "threads=1"])
    compare(engine, data, expected, run(cmd, data))
    if stage >= 3 and part != "searches":
        from mutation import check_skip
        check_skip(run, cmd, WORK, HERE, fixture)
    return len(tests)


def check(engine, stage, part):
    WORK.mkdir(parents=True, exist_ok=True)
    completed = 0
    rust = WORK / "witness"
    if part != "ownership":
        run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    if part in ("all", "core", "scripts", "searches"):
        completed += core(engine, stage, rust, part)
    if stage >= 11 and part in ("all", "speed"):
        from speed import measure
        completed += measure(engine, run, V, FLAGS, GRANTS, rust, WORK)
    if stage >= 13 and part in ("all", "threads", "threads-1", "threads-2", "threads-4"):
        import threads
        grants = (int(part[-1]),) if part.startswith("threads-") else threads.GRANTS
        completed += threads.check(engine, run, compare, V, FLAGS, GRANTS, HERE, WORK, rust, grants)
    if stage >= 13 and part in ("all", "bounds", "batch", "records"):
        import bounds
        completed += bounds.check(engine, run, V, FLAGS, GRANTS, WORK, rust, part)
    if stage >= 12 and part in ("all", "ownership"):
        import mistakes
        completed += mistakes.check(engine, run, V, FLAGS, WORK)
    if not completed:
        raise ValueError(f"no cases for {part} through {stage}")
    return completed


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("native", "interpreter"))
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--part", choices=("all", "core", "scripts", "searches",
                                           "bounds", "batch", "records", "ownership", "speed",
                                           "threads",
                                           "threads-1", "threads-2", "threads-4"), default="all")
    args = parser.parse_args()
    try:
        n = check(args.engine, args.through, args.part)
    except Exception as err:
        print(f"failed through {args.through} {err}", flush=True)
        raise
    print(f"complete {args.engine} through {args.through} {args.part} expected={n} completed={n} mismatches=0")
