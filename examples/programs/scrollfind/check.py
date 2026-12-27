"""Drive the real program. Compute expected matches directly on physical cells."""
import difflib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path("examples/programs/scrollfind")
FIXTURES = HERE / "fixtures"
PLAIN = "[None None 0 0]"
COLOR = "[Some(Indexed(42)) Some(RGB(Rgb { r: 1, g: 2, b: 3 })) 2 31]"


def row(text, soft=False):
    cells = []
    for ch in text:
        cells.append(ch)
        if ch in "界😃":
            cells.append(None)
    return soft, cells


def grid(*rows, history=0):
    assert len(rows) > history
    assert all(len(cells) == len(rows[0][1]) for _, cells in rows)
    return history, list(rows)


def snapshot(active, hidden=None, styled=False):
    history, rows = active
    cols, height = len(rows[0][1]), len(rows) - history
    lines = [f"{cols} {height} {int(hidden is not None)} true false true false false",
             f"{cols} 0 false true {PLAIN}", "-", f"0 0 true false {COLOR}",
             f"0 {height - 1} 1 false true 0"]
    if hidden is not None:
        lines.append("0 0")
    for h, matrix in ([hidden, active] if hidden is not None else [active]):
        assert len(matrix) - h == height
        lines.append(f"history {h}")
        for soft, cells in matrix:
            assert len(cells) == cols
            wire = "+" if soft else "|"
            for x, ch in enumerate(cells):
                if ch is None:
                    wire += "< "
                    continue
                if styled and x == 1:
                    wire += COLOR
                if styled and x == 2 and cells[1] is not None:
                    wire += PLAIN
                wire += (">" if x + 1 < cols and cells[x + 1] is None else ".") + ch
            lines.append(wire)
    return ("\n".join(lines) + "\n.\n").encode()


def walk(rows, y, x, query):
    """Try one physical start. Step over the following occupied tail if present."""
    spans = []
    for ch in query:
        if x == len(rows[y][1]):
            if not rows[y][0] or y + 1 == len(rows):
                return []
            y, x = y + 1, 0
        cells = rows[y][1]
        if cells[x] != ch:
            return []
        end = x + 1
        if end < len(cells) and cells[end] is None:
            end += 1
        if not spans or spans[-1][0] != y:
            spans.append([y, x, end])
        else:
            spans[-1][2] = end
        x = end
    return spans


def expected(grids, queries, anchor):
    selected, ay, ax = anchor
    lines = []
    for q, query in enumerate(queries):
        hits = []
        starts = []
        for f, (h, rows) in enumerate(grids):
            for y, (_, cells) in enumerate(rows):
                for x in range(len(cells)):
                    spans = walk(rows, y, x, query)
                    if not spans:
                        continue
                    if f == selected:
                        starts.append(((y, x), len(hits)))
                    coords = " ".join(str(i) for triple in spans for i in triple)
                    hits.append(f"H {f} {str(y < h).lower()} {len(spans)} {coords}")
        lines.append(f"Q {q} {len(hits)}")
        lines.extend(hits)
        if starts:
            following = min((s for s in starts if s[0] > (ay, ax)), default=min(starts))
            previous = max((s for s in starts if s[0] < (ay, ax)), default=max(starts))
            lines.append(f"N {following[1]} {previous[1]}")
        else:
            lines.append("N - -")
    return "".join(line + "\n" for line in lines).encode()


def pack(frames, queries, anchor=(0, 0, 0)):
    fields = [len(frames), len(queries), *anchor]
    header = (" ".join(map(str, fields)) + "\n").encode()
    records = [q.encode() for q in queries] + frames
    return header + b"".join(str(len(r)).encode() + b":" + r for r in records)


def captured():
    raw = (FIXTURES / "viewer.snap").read_bytes()
    frames = [s + b"\n.\n" for s in raw.split(b"\n.\n")[:-1]]
    assert len(frames) == 6 and b"".join(frames) == raw
    resized = grid(row("abc[.]", True), row("界XYZ "), row("      "))
    grids = [
        grid(row("abc[.]界"), row("        "), row("        ")),
        grid(row("abc[.]界", True), row("XYZ     "), row("        ")),
        resized,
        grid(row("ALT   "), row("      "), row("      ")),
        resized,
        grid(*(row(str(i) * 3 + "   ") for i in range(1, 8)), history=4),
    ]
    queries = ["abc", "[.]", "界X", "ALT", "11", "old"]
    anchor = (2, 0, 1)
    assert pack(frames, queries, anchor) == (FIXTURES / "demo.in").read_bytes()
    want = expected(grids, queries, anchor)
    assert b"H 1 false 2 0 6 8 1 0 1\nH 2 false 1 1 0 3\n" in want
    assert b"Q 3 1\nH 3 false 1 0 0 3\n" in want
    assert b"H 5 true 1 0 1 3\n" in want and b"Q 5 0\n" in want
    return frames, grids, queries


def cases():
    frames, grids, queries = captured()
    queries += ["aa", "aaa", " ", "😃a", "cde", "a  b", "é", "e\u0301", "", "a" * 130]
    for i in range(26):
        g = grid(row(" aaa", True), row("😃aa", i % 2 == 0),
                 row("a  b"), row("ée\u0301 "), history=i % 3)
        hidden = grid(*(row("abc ") for _ in range(4)), history=i % 3)
        if i == 0:
            # Intermediate full rows and a hit larger than one output page.
            g = grid(*(row("a", True) for _ in range(150)), row("b"), history=4)
        frames.append(snapshot(g, hidden if i % 2 else None, styled=True))
        grids.append(g)
    anchor = (31, 0, 2)
    yield "full", pack(frames, queries, anchor), expected(grids, queries, anchor), 1

    soft = grid(row("abc", True), row("def"))
    hard = grid(row("abc"), row("def"))
    overlaps = grid(row("aaa", True), row("aaa"), history=1)
    tiny = [soft, hard, overlaps]
    wires = [snapshot(g) for g in tiny]
    assert wires[0].replace(b"+.a", b"|.a") == wires[1]
    qs = ["cde", "aa", "aaa", "missing"]
    for col, widths in [(0, [1, 2]), (1, [1])]:
        anchor = (2, col, col)
        want = expected(tiny, qs, anchor)
        assert want.startswith(b"Q 0 1\nH 0 false 2 0 2 3 1 0 2\nN - -\n")
        assert (b"N 1 4\n" if col == 0 else b"N 0 3\n") in want
        for width in widths:
            yield f"tiny-{col}", pack(wires, qs, anchor), want, width

    frame = snapshot(grid(row("abc"), row("界 ")))
    broken = frame.replace(b"< ", b". ")
    pos = frame.index(b"< ")
    yield "continuation", pack([wires[0], broken], qs), f"E 1 1 {pos} Continuation\n".encode(), 1
    invalid = frame.replace("界".encode(), b"\xff")
    pos = invalid.index(b"\xff")
    yield "utf8", pack([invalid], qs), f"E 0 1 {pos} Scalar\n".encode(), 1
    yield "limit", b" " * 262145, b"B 262144\n", 1

    mutation = expected([soft, soft, overlaps], qs, (2, 0, 0))
    assert mutation.startswith(b"Q 0 2\nH 0 false 2 0 2 3 1 0 2\nH 1 false 2 0 2 3 1 0 2\n")
    yield "mutant", pack(wires, qs, (2, 0, 0)), mutation, 1
    yield "owned", b"", b"", 1


def run(engine):
    compiler = os.environ["VALVALIA_COMPILER"]
    total = 9
    done = hits = spans = 0
    current = "building oracle"
    try:
        tests = list(cases())
        assert len(tests) == total
        Path("target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="target") as scratch:
            for src in HERE.glob("*.vva"):
                shutil.copy(src, scratch)
            index = Path(scratch) / "index.vva"
            source = index.read_text()
            assert source.count("self.new_run = !wraps;") == 1
            index.write_text(source.replace("self.new_run = !wraps;", "self.new_run = false;"))
            for name, data, want, width in tests:
                current = name
                src = HERE / "main.vva"
                grants = ["--grant", "input", "--grant", "out", "--grant", f"threads={width}"]
                if name == "mutant":
                    src = Path(scratch) / "main.vva"
                if name == "owned":
                    src = HERE / "owned.vva"
                    grants = []
                cmd = [compiler, "run", str(src), "--engine", engine, *grants]
                got = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True).stdout
                if got != want:
                    diff = difflib.unified_diff(want.decode().splitlines(), got.decode().splitlines())
                    raise AssertionError(f"{name} width {width}\n" + "\n".join(diff)[:1500])
                records = [line.split() for line in got.splitlines() if line.startswith(b"H ")]
                count = sum(int(fields[3]) for fields in records)
                if name != "mutant":
                    hits += len(records)
                    spans += count
                done += 1
                print(f"{engine} {name} width={width} hits={len(records)} spans={count}", flush=True)
                if name == "mutant":
                    print("Extra hard-row hit verified", got.splitlines()[2].decode(), flush=True)
    finally:
        outcome = "complete" if done == total else "failed in " + current
        print(f"{engine} expected={total} completed={done} hits={hits} spans={spans} {outcome}")


if __name__ == "__main__":
    if sys.argv[1:] not in (["interpreter"], ["native"]):
        raise SystemExit("usage: check.py interpreter|native")
    run(sys.argv[1])
