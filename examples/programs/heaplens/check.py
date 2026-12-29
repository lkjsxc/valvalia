"""Cumulative, byte-for-byte comparisons from the repository root."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import sys

from oracle import Graph, subsets
import speed
import controls
import joincheck
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
BUILD = Path("target/heaplens").resolve()
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]
RUST = BUILD / "reference"


def run(command, data=""):
    p = subprocess.run(command, input=data.encode(), capture_output=True, timeout=45)
    if p.returncode or p.stderr:
        raise RuntimeError(f"{command} exit {p.returncode}\n{p.stderr.decode()[:2000]}")
    return p.stdout.decode()


def fixture(name):
    return (HERE / "fixtures" / (name + ".heap")).read_text().strip()


def records():
    yield fixture("document"), """dump 3 4128 2 2
object 10 24 Document
object 20 8 Cache
object 30 4096 Buffer
root cache 20
root doc 10
edge 21 10 buffer 30
edge 32 20 recent 30
"""
    yield "object 4096 4294967295 Max", "dump 1 4294967295 0 0\nobject 4096 4294967295 Max\n"
    for block, reason in [
        ("", "1 empty"),
        ("object 0 1 Bad", "1 range"),
        ("object 4097 1 Bad", "1 range"),
        ("object x 1 Bad", "1 number"),
        ("object 1 0 Bad!", "1 name"),
        ("object 1 0 A\nobject 1 1 B", "2 duplicate-object"),
        ("root r 1\nroot r 2", "2 duplicate-root"),
        ("edge 1 1 f 2\nedge 1 2 g 1", "2 duplicate-rule"),
        ("root cache 1", "1 unknown"),
        ("object 2 4 A\nedge 2 2 f 4\nroot r 3", "2 unknown"),
        ("edge 1 2 f 3\nobject 3 4 A", "1 unknown"),
        ("object 1 4294967296 A", "1 range"),
        ("object 1 99999999999999999999999 A", "1 range"),
        ("object 1 4294967295 A\nobject 2 1 A", "2 total"),
        ("\nedge 1 2", "2 syntax"),
    ]:
        yield block, f"error {reason}\n"


def cases(n):
    yield from records()
    if n >= 2:
        for text in [fixture("document"), fixture("diamond"), "object 8 0 Alone"]:
            graph = Graph(text)
            yield text + "\n?live", graph.live(graph.answer())


    if n >= 3:
        for text in [fixture("weak"), fixture("late"),
                     fixture("weak").replace("root doc 2", ""),
                     fixture("late") + "\nedge 11 1 direct 8"]:
            graph = Graph(text)
            yield text + "\n?live", graph.live(graph.answer())
        yield "map 3 1 3 1\nobject 1 0 X", "error 1 unknown\n"
        yield "weak 1 1 x 1\nmap 1 1 1 1", "error 2 duplicate-rule\n"


    if n >= 4:
        for name in ["weak", "late", "diamond"]:
            text = fixture(name)
            graph = Graph(text)
            d = graph.answer()
            for k in graph.objects:
                proof = graph.why(d, k)
                yield text + f"\n?why {k}\n?replay {k}\n" + proof, (
                    proof + ("verified\n" if k in d else "invalid\n"))
        text = fixture("weak")
        yield text + "\n?replay 3\n0 1 root cache\n1 3 map 1 1 2", "invalid\n"
        yield text + "\n?replay 3\n0 1 root cache\n2 2 edge 2 3 back\n1 3 map 1 1 2", "invalid\n"


    if n >= 5:
        for name in ["weak", "diamond", "document", "late"]:
            text = fixture(name)
            g = Graph(text)
            answers = {s: g.answer(s) for s in subsets(g.roots)}
            expected = g.rank()
            queries = "\n?rank"
            for s, live in answers.items():
                for superset, smaller in answers.items():
                    if s <= superset:
                        assert smaller.keys() <= live.keys()
                queries += "\n?omit " + " ".join(sorted(s)) + "\n?live"
                expected += g.omitted(s) + g.live(answers[frozenset()])
            yield text + queries, expected
        yield fixture("weak") + "\n?omit doc doc", "lost 2 10\nfreed 2\nfreed 3\n"
        yield fixture("weak") + "\n?omit x", "error unknown-root\n"


    if n >= 6:
        for text in [fixture("late"), fixture("diamond"), fixture("document"),
                     fixture("diamond").replace("right", "root").replace("left", "root")]:
            g = Graph(text)
            d = g.answer()
            expected = g.fields(d) + g.live(d) + g.rank() + g.why(d, 4)
            for order in [text, "\n".join(reversed(text.splitlines()))]:
                yield order + "\n?fields?live?rank?why 4", expected


    if n >= 7:
        for name in ["document", "diamond", "weak", "late"]:
            text = fixture(name)
            g = Graph(text)
            queries = ""
            expected = ""
            for omit in subsets(g.roots):
                queries += "?audit " + " ".join(sorted(omit))
                rounds, scan, _ = g.costs(g.answer(omit))
                expected += f"scan {rounds} {scan}\n" + g.trace(omit)
            yield text + "\n" + queries, expected


    if n >= 8:
        for name in ["document", "diamond", "weak", "late"]:
            text = fixture(name)
            g = Graph(text)
            for omit in subsets(g.roots):
                names = " ".join(sorted(omit))
                yield text + f"\n?serial {names}?reverse {names}", g.workers(omit) * 2
        # Rules 6 and 10 share their source and worker. Rule 2 fires later.
        text = fixture("diamond") + "\nedge 10 1 shortcut 2"
        yield text + "\n?serial?reverse", Graph(text).workers() * 2


    if n >= 9:
        for text in [fixture("weak"), fixture("weak") + "\nobject 4 1 Extra\nedge 7 1 x 4"]:
            g = Graph(text)
            for a, b in [("doc", "cache"), ("cache", "doc")]:
                yield text + f"\n?switch {a} {b}", (
                    "rejected query\nrejected step\n" + g.workers([b])
                    + "restored\n" + g.workers())
        yield fixture("weak") + "\n?switch doc absent", "error unknown-root\n"


    if n >= 10:
        for name in ["weak", "late", "diamond"]:
            text = fixture(name)
            g = Graph(text)
            queries = "?fault missing?fault duplicate"
            expected = "error missing\nerror duplicate\n"
            for omit in subsets(g.roots):
                steps, _, _ = g.costs(g.answer(omit))
                for limit in [steps - 1, steps]:
                    queries += f"?limit {limit} " + " ".join(sorted(omit))
                    expected += g.limited(omit, limit)
            yield text + "\n" + queries, expected
        yield fixture("weak") + "?limit 4098?limit nope?fault x", (
            "error limit\nerror limit\nerror query\n")


    if n >= 13:
        yield fixture("document") + "?dump", next(records())[1]
        yield fixture("document") + "?omit doc\ncache?why?live x??switch doc", "error query\n" * 5
        names = [f"r{i:02}" for i in range(64)]
        text = "object 1 9 Last\n" + "\n".join(
            f"root {name} {1 if name == 'r63' else 2}" for name in names)
        text += "\nobject 2 0 Shared"
        # Exercise the top bit and the first rejected root count.
        yield text + "?joined serial savings r63", Graph(text).savings(["r63"])
        yield text + "\nroot overflow 1", "error 67 roots\n"
        yield fixture("join") + "?joined forward class Absent", "error class\n"


def compare(label, actual, expected):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    "expected", label, n=2)
        raise AssertionError("".join(diff)[:1800])


def mutant(engine):
    BUILD.mkdir(parents=True, exist_ok=True)
    data = fixture("weak")
    graph = Graph(data)
    assert sum(graph.objects[k][0] for k in graph.answer()) == 11
    expected = graph.omitted(["doc"]) + ".\n"
    assert expected == "lost 2 10\nfreed 2\nfreed 3\n.\n"
    with tempfile.TemporaryDirectory(dir=BUILD) as scratch:
        dest = Path(scratch)
        for source in HERE.glob("*.vva"):
            shutil.copy(source, dest)
        mark = dest / "mark.vva"
        original = mark.read_text()
        guard = "r.key != 0 && a.depth[r.key] >= a.rounds"
        assert original.count(guard) == 1
        mark.write_text(original.replace(guard, "false"))
        for root in (HERE, dest):
            actual = run([V, "run", root / "main.vva", *FLAGS, "--engine", engine,
                          *GRANTS], data + "\n?omit doc")
            try:
                compare(engine, actual, expected)
            except AssertionError:
                if root == HERE or actual != "lost 0 0\n.\n":
                    raise
                print("mutant rejected", engine, repr(actual))
            else:
                assert root == HERE
                print("original accepted", engine, repr(actual))
    print("complete 2/2 removal controls")


def check(engine, n, section, width):
    BUILD.mkdir(parents=True, exist_ok=True)
    if n >= 12 and section in ("all", "controls"):
        controls.check(V, FLAGS, engine, BUILD)
    if section == "controls":
        if n < 12:
            raise ValueError("controls begin at 12")
        return
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", RUST])
    batch = list(cases(n))
    data = "\n---\n".join(text for text, _ in batch)
    expected = "".join(output + ".\n" for _, output in batch)
    dumps = list(records())
    compare("rust", run([RUST], "\n---\n".join(t for t, _ in dumps)),
            "".join(r + ".\n" for _, r in dumps))
    ir = BUILD / "main.vvair"
    run([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
    if section == "threads" and n < 13:
        raise ValueError("joined checks begin at 13")
    if n >= 13 and section in ("all", "threads"):
        for grant in ([width] if width else [1, 2, 4]):
            joincheck.check(engine, grant, ir, GRANTS, RUST, fixture, run, compare)
        if section == "threads":
            return
    command = speed.command(engine, ir, GRANTS)
    if section in ("all", "core"):
        compare(engine, run(command, data), expected)
        print(f"complete through {n} {engine} {len(batch)}/{len(batch)} snapshots Rust dumps {len(dumps)}", flush=True)
    if n >= 11 and section in ("all", "timings"):
        speed.benchmark(command, engine)
        speed.benchmark([RUST], "rust")
        print("complete 8/8 timing rows")
    if section == "timings" and n < 11:
        raise ValueError("timings begin at 11")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--section", choices=["all", "core", "timings", "controls", "threads"], default="all")
    parser.add_argument("--width", type=int, choices=[1, 2, 4])
    parser.add_argument("--mutant", action="store_true")
    args = parser.parse_args()
    try:
        if args.mutant:
            mutant(args.engine)
        else:
            check(args.engine, args.through, args.section, args.width)
    except Exception as exc:
        print(f"failed through {args.through} {args.engine} {exc}", file=sys.stderr)
        raise
