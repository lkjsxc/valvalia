"""Run from the repository root. One input line and one complete reply per case."""
import argparse
import os
import shutil
from pathlib import Path
import subprocess

import oracle
import scheduling

HERE = Path(__file__).resolve().parent
WORK = Path("target/boardroute")
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(argv, data=b""):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=120).stdout


def cases(stage):
    for i in range(1, stage+1):
        group = (HERE / "fixtures" / f"{i:02}.txt").read_text().splitlines()
        if not group:
            raise AssertionError(f"empty stage {i}")
        yield from group
        if i == 13:
            yield from scheduling.matrix()
        if i == 4:
            for mask in range(64):
                cells = "." + "".join("#" if mask >> bit & 1 else "." for bit in range(6)) + "."
                yield f"find {cells[:2]}/{cells[2:4]} {cells[4:6]}/{cells[6:]} A:0:7"


def lines(rows):
    return "".join(s + "\n" for s in rows).encode()


def compare(label, data, got, expected):
    if got != expected:
        actual = got.splitlines()
        for i, want in enumerate(expected.splitlines()):
            found = actual[i] if i < len(actual) else None
            if found != want:
                raise AssertionError((label, i, data.splitlines()[i], want, found))
        raise AssertionError(f"{label} extra output or missing newline")


def wrong_version(engine):
    # Keep the fixture, input path and oracle identical. Only change the guard.
    copy = WORK / "wrong"
    copy.mkdir(exist_ok=True)
    for f in HERE.glob("*.vva"):
        shutil.copyfile(f, copy / f.name)
    src = copy / "reuse.vva"
    guard = "if opened(old, next, now, i) { return false; }"
    assert src.read_text().count(guard) == 1
    src.write_text(src.read_text().replace(guard, ""))
    line = (HERE / "fixtures/08.txt").read_text().splitlines()[0]
    expected = lines([oracle.answer(line)])
    fixed = b"A=2/0:0-1-2|111000000000"
    detour = b"A=4/0:0-3-4-5-2|101111000000"
    assert expected.count(fixed) == expected.count(detour) == 1
    cmd = [V, "run", copy / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    got = run(cmd, lines([line]))
    compare("mutant", lines([line]), got, expected.replace(fixed, detour))
    print("shortcut correct", expected.decode().strip(), "mutant", got.decode().strip())


def measure(engine, model):
    import socket
    jobs = (HERE / "fixtures/11.txt").read_text().splitlines()
    wanted = [oracle.profile(line) for line in jobs]
    data = lines(jobs)
    cmd = [V, "run", HERE / "profile.vva", *FLAGS, "--engine", engine,
           *GRANTS, "--grant", "clock"]
    results = [(engine, run(cmd, data)), ("Rust", run([model], data.replace(b"reuse ", b"profile ")))]
    print("timers", socket.gethostname(), "ns full reuse | pops full reuse | searches full reuse | redo cacheB proposalsB")
    for name, output in results:
        samples = output.decode().splitlines()
        assert len(samples) == len(jobs) == 4
        for i, (reply, (counts, text)) in enumerate(zip(samples, wanted)):
            *fields, result = reply.split(" ", 9)
            metrics = list(map(int, fields))
            assert result == text and metrics[4:] == counts, (name, reply, counts, text)
            for pops, searches in zip(metrics[2:4], counts[:2]):
                assert searches <= pops <= searches * 251
            assert min(metrics[:2]) > 0
            print(name, i, *metrics)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    rows = list(cases(args.through))
    data = lines(rows)
    expected = lines(map(oracle.answer, rows))
    (WORK / "expected.txt").write_bytes(expected)
    (WORK / "input.txt").write_bytes(data)
    total = len(rows) * 2 + int(args.through >= 8)
    if args.through >= 11:
        total += 8
    if args.through >= 12:
        total += 22
    if args.through >= 13:
        group = (HERE / "fixtures/13.txt").read_text().splitlines()
        extra = 2 + 3 * (len(group) + len(list(scheduling.matrix())))
        if args.engine == "native":
            extra += 9
        total += extra
    done = 0
    try:
        model = WORK / "model"
        run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", model])
        compare("rust", data, run([model], data), expected)
        done += len(rows)
        cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine, *GRANTS]
        if args.through >= 13:
            cmd.extend(["--grant", "threads=1"])
        compare(args.engine, data, run(cmd, data), expected)
        done += len(rows)
        if args.through >= 8:
            wrong_version(args.engine)
            done += 1
        if args.through >= 11:
            measure(args.engine, model)
            done += 8
        if args.through >= 12:
            import mistakes
            mistakes.check(args.engine, V, FLAGS, WORK, run)
            done += 22
        if args.through >= 13:
            scheduling.verify(args.engine, V, FLAGS, GRANTS, WORK, HERE, run, compare, lines, oracle)
            done += extra
        if not total or done != total:
            raise AssertionError("incomplete")
    finally:
        print(f"through {args.through} Rust + {args.engine} expected={total} "
              f"completed={done} missing={total-done} "
              f"{'complete' if done and done == total else 'failed'}")


if __name__ == "__main__":
    main()
