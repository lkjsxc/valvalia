"""Compare complete reports, in batches, on one engine per invocation."""
import argparse
import os
from pathlib import Path
import subprocess
import oracle

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2] / "target" / "spottrack"
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def cases(stage):
    if stage >= 13:
        yield from oracle.journals()
        yield from oracle.offers()
        yield from oracle.losing_offers()
    if stage >= 10:
        yield from oracle.cancelled()
    if stage >= 9:
        yield from oracle.contention("commit")
    if stage >= 8:
        yield from oracle.routed("slots")
        yield "slots 1 0 alternate forward|0", "error 0 3 slots\n"
    if stage >= 7:
        yield from oracle.histories("audit")
        yield from oracle.histories("compact")
    if stage >= 6:
        yield from oracle.histories("walk")
    if stage >= 5:
        yield from oracle.histories("paths")
    if stage >= 4:
        yield from oracle.assignments()
    if stage >= 3:
        yield from oracle.edges()
    if stage >= 2:
        yield from oracle.predictions()
    yield from zip((HERE / "frames.txt").read_text().splitlines(),
                   (HERE / "frames.out").read_text().split(".\n")[:-1], strict=True)
    yield "frames|" + "|".join(map(str, range(33))), "error 33 1 limit\n"


def run(argv, data=b"", deadline=240):
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, timeout=deadline)
    if result.returncode:
        raise SystemExit(f"{argv[0]} exited {result.returncode}")
    return result.stdout


def compare(label, actual, expected, records):
    (WORK / label).write_bytes(actual)
    if actual != expected:
        rows = actual.decode().split(".\n")
        for i, (line, want) in enumerate(records):
            if rows[i:i+1] != [want]:
                raise SystemExit(f"{label} case {i} {line}\nexpected {want!r}\ngot {rows[i:i+1]!r}")
        raise SystemExit(f"{label} trailing output or bad terminator")


def mutation(cmd):
    scratch = WORK / "greedy"
    scratch.mkdir(exist_ok=True)
    for src in HERE.glob("*.vva"):
        (scratch / src.name).write_bytes(src.read_bytes())
    table = scratch / "table.vva"
    code = table.read_text()
    anchor = "    best(&solve(rows, width))"
    assert code.count(anchor) == 1
    table.write_text(code.replace(anchor, (HERE / "greedy.txt").read_text()))
    records = list(oracle.assignments())[:2]
    data = "".join(line + "\n" for line, _ in records).encode()
    command = [scratch / "main.vva" if arg == HERE / "main.vva" else arg for arg in cmd]
    got = run(command, data).decode()
    bad = "match 1 7 1/1\nmiss 2\nbirth 3 8\n"
    assert records[0][1] == "match 1 8 4/1\nmatch 2 7 1/1\n"
    assert got == bad + ".\n" + records[1][1] + ".\n", got
    print("greedy mismatch", repr(bad), "expected", repr(records[0][1]),
          "control agrees", repr(records[1][1]))


def lost_offer(cmd):
    scratch = WORK / "losing"
    scratch.mkdir(exist_ok=True)
    for src in HERE.glob("*.vva"):
        (scratch / src.name).write_bytes(src.read_bytes())
    proposal = scratch / "proposal.vva"
    code = proposal.read_text()
    anchor = "            offers.push(explain(plan, &rows, frame));"
    assert code.count(anchor) == 1
    proposal.write_text(code.replace(anchor, (HERE / "losing.txt").read_text()))
    records = list(oracle.losing_offers())
    data = "".join(line + "\n" for line, _ in records).encode()
    command = [scratch / "main.vva" if arg == HERE / "main.vva" else arg for arg in cmd]
    got = run([*command, "--grant", "threads=2"], data).decode()
    assert got == "error 2 1 exchange\n.\n" * 2 + records[2][1] + ".\n", got
    print("dominated losing offer rejected for cost and tie, correct second ID accepted")


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    records = list(cases(stage))
    data = "".join(line + "\n" for line, _ in records).encode()
    expected = "".join(want + ".\n" for _, want in records).encode()
    (WORK / "input").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", rust])
    compare("rust", run([rust], data), expected, records)
    cmd = [COMPILER, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(cmd, data), expected, records)
    if stage >= 4:
        mutation(cmd)
    if stage >= 11:
        import benchmark
        benchmark.compare(engine, run, COMPILER, FLAGS, GRANTS, rust, WORK)
    if stage >= 12:
        import ownership
        ownership.examine(COMPILER, FLAGS, engine, WORK / "ownership")
    if stage >= 13:
        import concurrency
        lost_offer(cmd)
        concurrency.matrix(engine, run, compare, COMPILER, FLAGS, GRANTS, rust, WORK, HERE)
    print(f"PASS {engine} through {stage}, {len(records)} reports match Python fixtures and Rust")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    check(args.engine, args.through)
