"""Independent CSV and reconciliation checks. Run at the worktree root."""
import argparse
import csv
import io
import json
import os
from decimal import Decimal
from itertools import zip_longest
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

HERE = Path("examples/programs/ledgerjoin")
HEADER = b"reference,currency,amount,note\n"
KINDS = ("exact", "changed", "left", "right")


def parse(data):
    stream = io.StringIO(data.decode(), newline="")
    physical = stream.readlines()
    stream.seek(0)
    reader = csv.reader(stream, strict=True)
    names = next(reader)
    rows = {}
    for number in range(1, 130):
        start = "".join(physical[:reader.line_num])
        cells = next(reader, None)
        if cells is None:
            return rows
        row = dict(zip(names, cells, strict=True))
        key = row["reference"], row["currency"]
        cents = int(Decimal(row["amount"]) * 100)
        rows[number] = (key, [number, 1 + start.count("\n"), len(start.encode()), cents, row["note"]])
    raise AssertionError("oracle input too long")


def expected(data, request):
    left, right = map(parse, data)
    keys = {key for table in (left, right) for key, _ in table.values()}
    pairs = []

    def emit(kind, i, j):
        a = left[i][1] if i else None
        b = right[j][1] if j else None
        pairs.append(["pair", *key, kind, a, b])

    for key in sorted(keys):
        unused = [n for n in left if left[n][0] == key]
        other = [n for n in right if right[n][0] == key]
        for i in unused.copy():
            for j in other:
                if left[i][1][3] == right[j][1][3]:
                    emit("exact", i, j)
                    unused.remove(i)
                    other.remove(j)
                    break
        unused.sort(key=lambda n: (left[n][1][3], n))
        other.sort(key=lambda n: (right[n][1][3], n))
        for i, j in zip_longest(unused, other):
            emit("changed" if i and j else "left" if i else "right", i, j)

    def summary(currency, ref=None):
        def include(key):
            return key[1] == currency and (ref is None or key[0] == ref)

        kinds = [p[3] for p in pairs if include(p[1:3])]
        a, b = [sum(r[3] for k, r in table.values() if include(k)) for table in (left, right)]
        return [*(kinds.count(k) for k in KINDS), a, b, b - a]

    totals = []
    detail = []
    for currency in sorted({k[1] for k in keys}):
        totals.append(["total", currency, *summary(currency)])
        lines = [n for n, p in enumerate(pairs, 1) if p[1:3] == [request, currency]]
        if lines:
            detail.append([currency, min(lines), max(lines), *summary(currency, request)])
    records = pairs + totals + ([["detail", request, detail]] if request else [])
    return records, (len(left), len(right))


def export(rows, order=(0, 1, 2, 3)):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    for row in [HEADER.decode().strip().split(","), *rows]:
        writer.writerow([row[i] for i in order])
    return out.getvalue().encode()


def positives():
    demo = tuple((HERE / "demo" / name).read_bytes() for name in ("left.csv", "right.csv"))
    key = '星,"x"'
    left = [(key, "a", value, f"{i}\r\n\"λ,\t\\\x00") for i, value in
            enumerate(["9.00", "2.00", "-3.00", "2.00", "-3.00", "+0.00", "2.00"])]
    right = [(key, "a", value, f'R{i}"') for i, value in
             enumerate(["2.00", "-0.00", "2.00", "8.00", "1.00", "1.00"])]
    mixed = (export(left + [(key, "A", "8.00", "")], (3, 2, 0, 1)),
             export(right + [("other", "a", "+2.00", "tail")])[:-2])
    edge = [("cap", "X", "-10000000000000.00", str(i)) for i in range(128)]
    extremes = (export(edge), export([(k, c, a[1:], n) for k, c, a, n in edge]))
    prefix = HEADER + b"z,Y,0001.23,"
    maximum = prefix + b"x" * (32768 - len(prefix))
    return [
        ("demo", demo, "A"),
        ("duplicates", mixed, key),
        ("extremes", extremes, ""),
        ("bytes", (maximum, HEADER), "absent"),
        ("empty", (HEADER, HEADER), ""),
    ]


def negatives():
    h = HEADER
    n = len(h)
    first = b'x,a,0.00,"two\nlines"\r\n'
    broken = h + first + b'y,a,0.00,"oops\n'
    duplicate = b"reference,amount,currency,amount\n"
    return [
        ("both", duplicate, broken, [1, 0, 1, 26, "duplicate"]),
        ("eof", h, broken, [2, 2, 5, len(broken), "unclosed"]),
        ("missing", h, b"reference,currency,note", [2, 0, 1, 0, "missing"]),
        ("unknown", h, b"name,currency,amount,note", [2, 0, 1, 0, "unknown"]),
        ("short", h + b"x,y,1.00", h, [1, 1, 2, n, "short"]),
        ("extra", h + b"x,y,1.00,,", h, [1, 1, 2, n + 10, "extra"]),
        ("blank", h + first + b'" \t",Y,1.00,', h, [1, 2, 4, n + len(first), "reference"]),
        ("currency", h + b"x,,1.00,", h, [1, 1, 2, n + 2, "currency"]),
        ("quote", h + b'x",Y,1.00,', h, [1, 1, 2, n + 1, "quote"]),
        ("suffix", h + b'"x" ,Y,1.00,', h, [1, 1, 2, n + 3, "after_quote"]),
        ("cr", h + b"x,y,1.00,\r", h, [1, 1, 2, n + 9, "cr"]),
        ("utf8", h + b'x,y,1.00,"a\n\xff"', h, [1, 1, 3, n + 12, "utf8"]),
        ("bounds", h, b"x" * 32769, [2, 0, 1, 0, "size"]),
        ("rows", h + b"x,y,1.00,\n" * 129, h, [1, 129, 130, n + 1280, "rows"]),
        ("left-first", h + b"x,y,1.1,", None, [1, 1, 2, n + 4, "amount"]),
        ("open", h, None, [2, 0, 1, 0, "open"]),
        *[(f"amount-{i}", h + b"x,y," + a + b",", h, [1, 1, 2, n + 4, "amount"])
          for i, a in enumerate([b"-10000000000000.01", b"1.000", b".00", b"1e2.00"])],
    ]


def check(engine, root):
    compiler = os.environ["VALVALIA_COMPILER"]
    fixtures = root / "files"
    fixtures.mkdir()
    good = positives()
    bad = negatives()
    done = []
    count = 0
    # Tiny baseline, width control, mutant, reordered schema, public/private probes.
    plan = len(good) + len(bad) + 6

    def run(data, request="", width=1, source=HERE, code=0):
        nonlocal count
        for name, value in zip(("left.csv", "right.csv"), data, strict=True):
            path = fixtures / name
            if value is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(value)
        cmd = [compiler, "run", source / "main.vva", "--engine", engine,
               "--grant", f"files={fixtures}", "--grant", "input", "--grant", "out",
               "--grant", "status", "--grant", f"threads={width}"]
        stdin = (request + "\r\n").encode() if request else b""
        result = subprocess.run(cmd, input=stdin, capture_output=True, timeout=55)
        assert result.returncode == code and not result.stderr, (
            result.returncode, result.stderr[:500], result.stdout[:300])
        lines = result.stdout.split(b"\n")
        assert lines.pop() == b""
        records = [json.loads(line) for line in lines]
        count += len(records)
        return records, result.stdout

    def verify(name, data, request, **kwargs):
        target, sizes = expected(data, request)
        actual, raw = run(data, request, **kwargs)
        for side, size in enumerate(sizes, 4):
            ids = [p[side][0] for p in actual if p[0] == "pair" and p[side] is not None]
            assert sorted(ids) == list(range(1, size + 1)), (name, side, ids)
        for i, (a, b) in enumerate(zip_longest(actual, target)):
            assert a == b, (name, i, str(a)[:300], str(b)[:300])
        done.append(name)
        return actual, raw

    try:
        tiny = (HEADER + b"x,Q,1.00,a\nx,Q,2.00,b\n", HEADER + b"x,Q,2.00,c\nx,Q,3.00,d\n")
        baseline, raw = verify("tiny", tiny, "")
        assert verify("width", tiny, "", width=2)[1] == raw
        scratch = root / "src"
        scratch.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, scratch)
        pair = scratch / "pair.vva"
        source = pair.read_text()
        begin = source.index("        if let Some(queue)")
        end = source.index("        remaining.push", begin)
        # Leave every right row in its ordered queue, sort all left rows.
        pair.write_text(source[:begin] + source[end:])
        wrong, _ = run(tiny, source=scratch)
        exact, change, total = baseline
        assert exact[3] == "exact" and change[3] == "changed"
        assert wrong == [
            [*change[:4], change[4], exact[5]],
            [*change[:4], exact[4], change[5]],
            [*total[:2], 0, 2, *total[4:]],
        ], wrong
        done.append("mutant")
        print(engine, "mutant: L1-R1 L2-R2 changed, baseline L2=R1 L1->R2, totals", total[-3:], flush=True)
        pair.write_text(source)

        schema = scratch / "schema.vva"
        text = schema.read_text()
        note = "    pub note: T,\n"
        assert text.count(note) == 1
        schema.write_text(text.replace(note, "").replace("    pub reference", note + "    pub reference"))
        verify("reorder", *good[0][1:], source=scratch)
        # Isolate the field loop from direct field reads by the converter.
        (scratch / "main.vva").write_text((HERE / "visibility.vva").read_text())
        cmd = [compiler, "check", scratch / "main.vva"]
        subprocess.run(cmd, check=True, timeout=55)
        done.append("public")
        schema.write_text(text.replace("pub note:", "note:"))
        reject = subprocess.run(cmd, capture_output=True, timeout=55)
        diagnostic = reject.stderr + reject.stdout
        assert reject.returncode == 1 and b"header.vva:" in diagnostic and (
            b"E_STAGE cannot visit private field Record.note" in diagnostic), diagnostic
        done.append("private")
        for case in good:
            verify(*case)
        for name, left, right, error in bad:
            actual, _ = run((left, right), code=2)
            assert actual == [["error", *error]], (name, actual, error)
            done.append(name)
        assert len(done) == plan
    finally:
        result = "complete" if len(done) == plan else f"failed after {done[-1:]}, see traceback"
        print(f"{engine} expected={plan} completed={len(done)} records={count} {result}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="target", prefix="ledgerjoin-") as work:
        check(args.engine, Path(work))
