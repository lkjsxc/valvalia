"""Compare complete transcripts, one compiler invocation for a suite of sessions."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import mistakes
from oracle import session, batches
import speed
import threaded

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
ROOT = HERE.parents[2]
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
HEAD = "symbols f x y g\n"
RECUR = (FIX / "recursive.trace").read_text()


MIXED = HEAD + """0 1 enter f
0 2 set y 0
1 1 enter g
0 3 set x -1
0 1 enter f
1 3 set x 17
0 3 set x 20
0 4 return
1 3 set x 17
0 3 set x 0
0 4 return
"""


def short_traces():
    for t in range(2):
        for name in ["x", "y"]:
            for final in ["", f"{t} 3 return\n"]:
                yield HEAD + f"{t} 1 enter f\n{t} 2 set {name} 0\n{1-t} 1 enter g\n" + final
            other = "y" if name == "x" else "x"
            paired = (HEAD + f"{t} 1 enter f\n{1-t} 1 enter g\n"
                      f"{t} 2 set {name} 0\n{1-t} 2 set {other} -3\n")
            yield paired
            yield paired + f"{1-t} 3 return\n{t} 3 return\n"


def every_stop(trace):
    return [q for i in range(len(trace.splitlines())) for q in [f"seek {i}", "show 0", "show 1"]]


def cases(n):
    yield "rows", RECUR + "script\n" + (FIX / "rows.script").read_text(), (FIX / "rows.out").read_text()
    yield "integer", HEAD + "7 1 enter g\n7 2 set x -9223372036854775808\nscript\nrows\n", (
        "1 7 1 enter g\n2 7 2 set x -9223372036854775808\n")
    for source, loc in [
        ("symbols f f", "1 3 name"), ("symbols 3", "1 2 name"),
        ("symbols f\n0 1 enter h", "2 4 name"), ("symbols\n8 1 return", "2 1 thread"),
        ("symbols\n0 0 return", "2 2 line"), ("symbols\n0 xx return", "2 2 number"),
        ("symbols x\n1 1 set x 9223372036854775808", "2 5 number"),
        ("symbols\n0 1 return extra", "2 3 event"),
    ]:
        yield loc, source + "\nscript\nrows\n", f"error {loc}\n"
    yield "queries", HEAD + "script\n" + "\n"*513, "error 515 1 queries\n"

    if n >= 2:
        for trace in (RECUR, MIXED):
            yield session("calls", trace, ["changes"])
        for op in ["return", "set x 0"]:
            yield "empty", HEAD + f"2 1 {op}\nscript\n", "error 2 1 empty\n"
        yield "depth", HEAD + "0 1 enter f\n"*65+"script\n", "error 66 1 depth\n"
        group = "0 1 enter f\n0 2 set x 0\n0 3 set y 4\n0 4 set g 3\n"
        yield "live", HEAD + group*43+"script\n", "error 173 1 live\n"

    if n >= 3:
        for trace in [MIXED, RECUR, *short_traces()]:
            yield session("every stop", trace, every_stop(trace))
        yield session("bad seek", RECUR, ["seek 5", "seek 9", "where", "seek -1", "show 0", "show 8"])

    if n >= 4:
        for trace in [MIXED, RECUR, *short_traces()]:
            count = len(trace.splitlines())
            ops = ["next"]*count + ["back"]*count
            yield session("undo", trace, [c for op in ops for c in [op, "show 0", "show 1"]])
        yield session("turns", RECUR, ["seek 5", "back", "show 0", "back", "show 0", "next",
                                       "next", "back", "back", "next", "show 0"])

    if n >= 5:
        for trace in (MIXED, RECUR, (FIX/"tree.trace").read_text()):
            yield session("trees", trace, [f"{op} {t}" for t in range(3) for op in ["tree", "names"]])

    if n >= 6:
        for trace in [MIXED, RECUR, *short_traces()]:
            cmds = []
            for t in range(2):
                cmds += [f"thread {t}"]
                for op in ["step", "over", "out"]:
                    cmds += ["seek 2", op+" +", "show 1", op+" -", "show 0"]
            yield session("directions", trace, cmds)
        yield session("through return", MIXED, ["seek 4", "over +", "show 1", "seek 7",
                       "out -", "thread 1", "step +", "out +", "where", "thread 8"])

    if n >= 7:
        yield session("conditions", RECUR, ["break f 1 x 0", "continue +", "break f 3 x 9",
                      "continue +", "show 0", "break f 2 x 4", "continue -", "continue -",
                      "clear f 2", "clear f 2", "break f 3 x 4", "continue +", "break f 1",
                      "continue +", "continue -", "break h 1", "break f 1 absent 0"])
        for trace in [MIXED, *short_traces()]:
            yield session("breaks", trace, ["break f 1", "break f 2 x 0", "break g 1",
                          "continue +", "continue +", "thread 1", "continue +", "continue -",
                          "thread 0", "continue -", "where"])

    if n >= 8:
        yield regression()
        for trace in [RECUR, MIXED, *short_traces()]:
            t = trace.splitlines()[1].split()[0]
            cmds = [f"thread {t}", "watch 1 x", "seek 1", "watch 1 x", "last 1 x", "find +",
                    "last 1 x", "find +", "find -", "last 1 y", "thread 7", "find -"]
            yield session("watch", trace, cmds)
        yield session("unchanged", MIXED, ["seek 3", "thread 1", "watch 3 x", "find +",
                      "find +", "seek 11", "find -", "last 3 x", "watch 1 x", "find -"])

    if n >= 9:
        for trace in [RECUR, MIXED]:
            cmds = every_stop(trace) + ["back", "show 0", "seek 1", "watch 1 x", "find +",
                    "last 1 x", "find +", "find -", "seek 5", "last 1 x", "break f 3 x 9",
                    "seek 0", "continue +", "continue -", "seek 8", "back", "show 0"]
            for spacing in [1, 4, 23]:
                yield session("checkpoint", trace, [f"index {spacing}", *cmds, "replay", *cmds])
        yield session("invalid", RECUR, ["index 1", "index 0", "index abc", "seek 5", "seek 6",
                      "seek 1 2", "restart", "where", "watch 3 x", "find +", "show 0"])
        yield session("same value", MIXED, ["index 3", "thread 1", "seek 9", "last 3 x",
                      "watch 3 x", "find -", "find +", "last 3 x", "show 0"])

    if n >= 10:
        commands = ["changes", "index 4", *every_stop(MIXED), "back", "show 0",
                    "last 1 x", "seek 1", "watch 1 x", "find +", "find +", "find -"]
        yield batches((FIX/"retry.trace").read_text(), commands, MIXED)
        for stride, k in [(1, 4), (4, 1), (6, 5), (19, 23)]:
            yield batches(chunk(MIXED, stride), [f"index {k}", *commands[2:]], MIXED)
        yield "stamp", HEAD+"record 7\nbatch 7 a\nscript\n", "error 3 3 number\n"


def chunk(trace, stride):
    head, *rows = trace.splitlines()
    text = head+"\nrecord 71\n"
    for seq, start in enumerate(range(0, len(rows), stride), 1):
        text += f"batch 71 {seq}\n"+"\n".join(rows[start:start+stride])+"\n"
    return text


def regression():
    case = session("recursive writer", RECUR, (FIX/"last.script").read_text().splitlines())
    if case[2] != (FIX/"last.out").read_text():
        raise ValueError("recursive fixture and oracle disagree")
    return case


def mutant(command, tmp):
    _, source, want = regression()
    scratch = tmp / "wrong"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, scratch)
    path = scratch/"watch.vva"
    text = path.read_text()
    if text.count("c.id == key.frame") != 1:
        raise ValueError("mutation site")
    path.write_text(text.replace("c.id == key.frame", "c.function == key.function"))
    changed = command.copy()
    changed[2] = scratch/"main.vva"
    got = run(changed, source.encode())
    wrong = want.replace("event 2 frame 1 - -> 4", "event 4 frame 3 - -> 9")
    if got != (wrong+".\n").encode() or wrong == want:
        raise ValueError(f"unexpected mutation outcome {got!r}")
    try:
        verify("mutant", [regression()], got)
    except ValueError:
        print(f"mutation rejected: expected {want.splitlines()[-1]}, observed {wrong.splitlines()[-1]}")
        return
    raise ValueError("mutation survived")


def run(cmd, data=b"", timeout=180):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True, timeout=timeout).stdout


def verify(which, suite, actual):
    groups = actual.split(b".\n")
    for i, (label, _, want) in enumerate(suite):
        got = groups[i].decode() if i < len(groups) else ""
        if got != want or i >= len(groups)-1:
            diff = next((j for j, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            raise ValueError(f"{which} case {i} {label} at {diff} expected {want[diff:diff+120]!r} got {got[diff:diff+120]!r}")
    if len(groups) != len(suite)+1 or groups[-1]:
        raise ValueError(f"{which} extra output")


def check(engine, n, tmp):
    suite = list(cases(n))
    scoped = list(threaded.suite(MIXED, RECUR, chunk)) if n >= 13 else []
    total = len(suite) + len(scoped)*len(threaded.WIDTHS)
    completed = 0
    success = False
    try:
        if not suite or (n >= 13 and not scoped):
            raise ValueError("no cases")
        data = "".join(src+"%%\n" for _, src, _ in suite).encode()
        expected = "".join(out+".\n" for _, _, out in suite).encode()
        (tmp / "expected").write_bytes(expected)
        model = tmp / "model"
        run(["rustc", "-O", "--edition=2021", HERE/"model.rs", "-o", model])
        verify("Rust", suite, run([model], data))
        command = [COMPILER, "run", HERE/"main.vva", *FLAGS, "--engine", engine,
                   "--grant", "input", "--grant", "out"]
        if n >= 13:
            command.extend(["--grant", "threads=1"])
        serial = command.copy()
        if n >= 13:
            ir = threaded.paired_ir(COMPILER, FLAGS, HERE/"main.vva", tmp, run)
            serial[2] = ir
        verify(engine, suite, run(serial, data))
        completed += len(suite)
        print(f"Rust and {engine} matched {len(expected)} bytes across {len(suite)} sessions")
        if n >= 8:
            mutant(command, tmp)
        if n >= 11:
            timed = [COMPILER, "run", HERE/"speed.vva", *FLAGS, "--engine", engine,
                     "--grant", "input", "--grant", "out", "--grant", "clock"]
            speed.measure(engine, model, timed, run)
        if n >= 12:
            mistakes.compare(COMPILER, FLAGS, engine, tmp, run)
        if n >= 13:
            threaded.corruption(COMPILER, FLAGS, engine, tmp, run)
            source = "".join(case+"%%\n" for _, case, _ in scoped).encode()
            expected = "".join(out+".\n" for _, _, out in scoped).encode()
            (tmp / "deliveries.expected").write_bytes(expected)
            verify("scoped Rust", scoped, run([model], source))
            for width in threaded.WIDTHS:
                cmd = serial[:-1] + [f"threads={width}"]
                verify(f"{engine} threads={width}", scoped, run(cmd, source))
                print(f"{engine} grant {width} matches scoped Rust and Python "
                      f"{len(scoped)}/{len(scoped)} sessions, {len(expected)} bytes")
                completed += len(scoped)
                if engine == "native":
                    sample = next(c for c in scoped if "71 paired" in c[1])
                    threaded.sample(COMPILER, FLAGS, ir, width, sample, tmp, run)
        success = True
    finally:
        state = "complete" if success and completed and completed == total else "failed (see exception)"
        print(f"through {n} {engine} expected {total} completed {completed} results {completed} "
              f"missing {total-completed} {state}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"target") as name:
        check(args.engine, args.through, Path(name))
