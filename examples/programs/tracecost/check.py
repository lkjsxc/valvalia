"""Compare whole text responses, including errors. Run from the repository root."""

import argparse
import difflib
import os
from pathlib import Path
import subprocess
import oracle
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
OPTIONS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def stalled():
    rows = ["run stalled", "thread 1 main", "map + 0 1 root + 1 2 v00",
            "enqueue 0 1", "sample 1 7 2 0 1"]
    for i in range(1, 33):
        rows.extend(["enqueue 1 1", "sample 1 2 2 0 1", "drain 0 1",
                     "enqueue 1 1", "sample 1 1 1 1", "drain 0 1",
                     f"map - 1 + 1 2 v{i:02}"])
    rows.extend(["enqueue 1 1", "sample 1 3 1 1", "drain 0 1", "drain 1 0"])
    return "\n".join(rows)


def cases(stage):
    yield (FIX / "read.trace").read_text(), (FIX / "read.out").read_text()
    if stage >= 2:
        data = (FIX / "maps.trace").read_text()
        expected = (FIX / "maps.out").read_text()
        compare("range model", oracle.audit(data).encode(), expected.encode())
        yield data, expected
    if stage >= 3:
        data = (FIX / "reuse.trace").read_text()
        yield data, oracle.frames(oracle.immediate(data))
    if stage >= 4:
        data = (FIX / "paths.trace").read_text()
        yield data, oracle.folded(oracle.immediate(data))
        yield "folded\nrun empty", ""
    if stage >= 5:
        for name in ("reuse", "paths"):
            body = (FIX / f"{name}.trace").read_text().split("\n", 1)[1]
            yield "hot\n" + body, oracle.hot(oracle.immediate(body))
        yield "hot\nrun empty", "total 0 0\n"
    if stage >= 6:
        data = (FIX / "diff.trace").read_text()
        a, b = data.split("\n", 1)[1].split("\n---\n")
        for left, right in [(a, b), (b, a), (a, a), ("run empty", a)]:
            yield f"diff\n{left.rstrip()}\n---\n{right}", oracle.diff(left, right)
        yield "diff\nrun single", "error 0 1 pair\n"
    if stage >= 7:
        body = (FIX / "paths.trace").read_text().split("\n", 1)[1]
        rows = oracle.immediate(body)
        for t, lo, hi in [("*", 0, 8), ("*", 0, 3), ("*", 3, 8), ("*", 2, 7),
                          ("*", 3, 3), (1, 0, 6), (2, 3, 9), (99, 0, 100)]:
            hits = [r for r in rows[lo:hi] if t == "*" or r[2] == t]
            yield f"select {t} {lo} {hi}\n{body}", oracle.folded(hits)
        yield f"select * 7 3\n{body}", "error 0 4 window\n"
    if stage >= 8:
        for name in ("delayed", "wrong"):
            data = (FIX / f"{name}.trace").read_text()
            yield data, oracle.replay(data)
    if stage >= 9:
        data = (FIX / "cancel.trace").read_text()
        for request in [data, data + "cancel 0\n", data + "cancel 2\n",
                        data + "cancel 4\n", data.replace("cancel 2", "cancel 1"),
                        "track\nrun nothing\n", "track\nrun bad\ncancel 0\n"]:
            yield request, oracle.replay(request)
    if stage >= 10:
        for mode in ("shared", "private"):
            for name in ("delayed", "cancel", "wrong", "stalled"):
                body = stalled() if name == "stalled" else (
                    FIX / f"{name}.trace").read_text().split("\n", 1)[1]
                data = mode + "\n" + body
                yield data, oracle.replay(data)
    if stage >= 11:
        from speed import workload
        case = (FIX / "prefix.trace").read_text()
        yield case, oracle.replay(case)
        for policy in ("shared", "private"):
            case = policy + "\n" + workload(2, 2, 10)
            yield case, oracle.replay(case)
        for word in ("0000000000000000000000004294967295", "4294967296x"):
            case = f"read\nrun n\nthread 1 t\nsample\t1  1\t1 {word}"
            expected = ("run n\nthread 1 t\nsample 0 1 1 4294967295\n"
                        if word.startswith("0") else "error 3 5 number\n")
            yield case, expected
    if stage >= 13:
        # Abort with pending claims and a partially edited draft. Only
        # the audit mode may keep running after a failed publication.
        header = "run abort\nthread 1 main\nmap + 1 10 parse\n"
        sample = "sample 1 7 1 4\n"
        bad = "map - 1 + 1 8 draw + 6 10 overlap"
        yield "hot\n" + header + sample + bad, "error 5 1 overlap\n"
        for mode in ("shared", "private"):
            yield mode + "\n" + header + "enqueue 0 1\n" + sample + bad, "error 6 1 overlap\n"
        data = (FIX / "rounds.trace").read_text()
        yield data, oracle.replay(data)
    prefix = "read\nrun test\nthread 9 io\n"
    for line, reason in [
        ("sample 9 4294967296 1 2", "3 overflow"),
        ("sample 9 3 2 104", "6 missing"),
        ("sample 9 3 1 4294967296", "5 overflow"),
        ("sample 9 0 1 1", "3 weight"),
        ("sample 9 1 0", "4 depth"),
        ("sample 9 1 257", "4 depth"),
        ("sample 9 1 1 -1", "5 number"),
        ("sample 9 1 1 0 9", "6 extra"),
        ("thread 9 x", "2 duplicate"),
        ("sample 8 3 1 1", "2 thread"),
        ("map + 1 2 bad;name", "5 name"),
        ("map + 1 2 @12", "5 name"),
        ("map + 1 2 " + "a" * 65, "5 name"),
        ("map -", "3 missing"),
        ("map ?", "2 edit"),
    ]:
        yield prefix + line, f"error 3 {reason}\n"


def execute(command, data):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=50).stdout


def compare(label, actual, expected):
    if actual != expected:
        delta = difflib.unified_diff(expected.decode().splitlines(True),
                                     actual.decode().splitlines(True), "expected", label)
        raise AssertionError("".join(delta)[:2500])


def run(engine, stage, tmp):
    fixtures = list(cases(stage))
    data = "\n%%\n".join(case.rstrip("\n") for case, _ in fixtures).encode() + b"\n"
    expected = "".join(reply + "%%\n" for _, reply in fixtures).encode()
    witness = tmp / "rust"
    subprocess.run(["rustc", "--edition=2024", HERE / "witness.rs", "-o", witness],
                   timeout=30, check=True)
    compare("rust", execute([witness], data), expected)
    cmd = [V, "run", HERE / "main.vva", *OPTIONS, "--engine", engine, *GRANTS]
    result = execute(cmd, data)
    compare(engine, result, expected)
    if stage >= 7:
        from collections import Counter
        replies = result.decode().split("%%\n")
        windows = {}
        for (case, _), reply in zip(fixtures, replies):
            header = case.splitlines()[0]
            if header.startswith("select * ") and not reply.startswith("error"):
                windows[header] = Counter({p: int(n) for p, n in
                                           (line.split() for line in reply.splitlines())})
        assert windows["select * 0 3"] + windows["select * 3 8"] == windows["select * 0 8"]
    if stage >= 10:
        for (case, _), reply in zip(fixtures, result.decode().split("%%\n")):
            if "\nrun stalled\n" in case:
                print(case.splitlines()[0], next(x for x in reply.splitlines() if x.startswith("cost ")))
    if stage >= 12:
        import safety
        safety.check(tmp, V, OPTIONS, engine)
    if stage >= 13:
        import parallel
        parallel.check(tmp, V, OPTIONS, GRANTS, engine, execute, compare,
                       zip((case for case, _ in fixtures), result.decode().split("%%\n")))
    print(f"complete through {stage} | {engine} and Rust | {len(fixtures)}/{len(fixtures)} requests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="target") as directory:
        run(args.engine, args.through, Path(directory))
