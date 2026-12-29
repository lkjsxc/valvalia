"""Cumulative, byte-for-byte comparisons from the repository root."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import sys

from oracle import Graph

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


def compare(label, actual, expected):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    "expected", label, n=2)
        raise AssertionError("".join(diff)[:1800])


def check(engine, n):
    BUILD.mkdir(parents=True, exist_ok=True)
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", RUST])
    batch = list(cases(n))
    data = "\n---\n".join(text for text, _ in batch)
    expected = "".join(output + ".\n" for _, output in batch)
    dumps = list(records())
    compare("rust", run([RUST], "\n---\n".join(t for t, _ in dumps)),
            "".join(r + ".\n" for _, r in dumps))
    command = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(command, data), expected)
    print(f"complete through {n} {engine} {len(batch)}/{len(batch)} snapshots Rust dumps {len(dumps)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, choices=range(1, 5), required=True)
    args = parser.parse_args()
    try:
        check(args.engine, args.through)
    except Exception as exc:
        print(f"failed through {args.through} {args.engine} {exc}", file=sys.stderr)
        raise
