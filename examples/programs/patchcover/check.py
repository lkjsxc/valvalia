"""Generate complete expected output before invoking either reader."""
import argparse
from itertools import permutations
import difflib
import edits
import speed
import threads
import controls
from oracle import lcov, summary, replay, one_record_peak
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def run(argv, **kw):
    proc = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=kw.pop("timeout", 90), **kw)
    if proc.returncode:
        raise SystemExit(f"{argv[0]} exited {proc.returncode}\n{proc.stderr.decode()}")
    return proc.stdout


def compare(path, got):
    path.with_suffix(".actual").write_bytes(got)
    expected = path.read_bytes()
    if expected != got:
        diff = difflib.unified_diff(expected.decode().splitlines(True), got.decode().splitlines(True),
                                    fromfile=str(path), tofile="actual")
        raise SystemExit("".join(diff)[:3000])


class Suite:
    def __init__(self, root):
        self.root = root
        self.commands = []
        self.expected = []
        self.rust = []
        self.rust_expected = []

    def put(self, text):
        name = f"in{len(list(self.root.iterdir()))}"
        (self.root / name).write_bytes(text.encode() if isinstance(text, str) else text)
        return name

    def case(self, command, output):
        self.commands.append(command + "\n")
        self.expected.append(output + ".\n")

    def info(self, text, output):
        name = self.put(text)
        self.case("lcov " + name, output)
        self.rust.append(self.root / name)
        self.rust_expected.append(output + ".\n")

    def verify(self, engine, ir=None):
        rust = self.root / "witness"
        run(["rustc", "--edition=2021", HERE / "witness.rs", "-o", rust])
        expected = self.root / "rust.expected"
        expected.write_text("".join(self.rust_expected))
        compare(expected, run([rust, *self.rust]))
        commands = "".join(self.commands).encode()
        (self.root / "commands").write_bytes(commands)
        expected = self.root / "product.expected"
        expected.write_text("".join(self.expected))
        v = Path(os.environ["VALVALIA_COMPILER"])
        argv = [v, "run", ir or HERE / "main.vva", "--no-store", "--library-dir",
                v.parent / "library", "--engine", engine, "--grant", "input",
                "--grant", f"files={self.root}", "--grant", "out"]
        compare(expected, run(argv, input=commands))


def pair(a, b):
    return [("", "f", {4: a, 5: b})]


def regression(t):
    for f in (HERE / "fixtures").iterdir():
        (t.root / f.name).write_bytes(f.read_bytes())
    events = [("A", 1, pair(1, 0)), ("B", 1, pair(0, 1)), ("A", 2, pair(0, 0))]
    t.case("retry 100 retry.diff retry.jobs retry.plan",
           replay([("f", 4), ("f", 5)], events, 100, {}))


def cases(t, n):
    t.info((HERE / "fixtures/one.info").read_text(), "file src/help.vva job\n1 9\n12 0\n")
    for body, error in [
        ("DA:3,0\n", "3 end"),
        ("DA:3,1\nDA:03,2\n", "3 duplicate"),
        ("DA:1,4294967296\n", "2 overflow"),
        ("DA:1000001,0\n", "2 overflow"),
        ("DA:0,2\n", "2 zero"),
        ("DA:2,-1\n", "2 number"),
        ("DA:2," + "1" * 1024, "2 length"),
        ("FN:3,ignored\n", "2 field"),
    ]:
        t.info("SF:x\n" + body, "error " + error + "\n")
    if n >= 2:
        t.info("TN:\r\nSF:a/x\r\nDA:1,0\r\nLF:1\r\nLH:0\r\nend_of_record\r\n"
               "TN:unit\nSF:a/x\nDA:4,2\nLH:1\nend_of_record\nSF:b/x\nLF:0\nend_of_record",
               "file a/x job\n1 0\nfile a/x unit\n4 2\nfile b/x job\n")
        for body, error in [
            ("LF:0\n", "3 found"), ("LH:1\n", "3 hit"), ("LF:1\nLF:1\n", "4 total"),
            ("LH:0\nDA:2,3\n", "4 order"),
            ("end_of_record\nTN:job\nSF:x\n", "5 pair"),
        ]:
            t.info("SF:x\nDA:1,0\n" + body + "end_of_record\n", f"error {error}\n")
    if n >= 3:
        hand = (HERE / "fixtures/multi.diff").read_text()
        for patch, added in [(hand, edits.read_patch(hand)), *map(edits.generated,
                              ["x==+======--x", "++", "---", "=+x-x=", ""])]:
            t.case("patch " + t.put(patch), "".join(f"+ {p} {k}\n" for p, k in added))
        for h, err in [
            ("@@ -1 +1,2 @@\n x\n", "5 count"),
            ("@@ -1 +1 @@\n x\n@@ -1 +2 @@\n+x\n-x\n", "5 overlap"),
            ("@@ -1 +1 @@\n x\n@@ -2 +1 @@\n x\n", "5 overlap"),
            ("@@ -0 +0 @@\n", "3 start"),
            ("@@ -0,0 +1 @@\n-x\n", "4 count"),
        ]:
            t.case("patch " + t.put("--- a/f\n+++ b/f\n" + h), f"error {err}\n")
    if n >= 4:
        diff = t.put(hand)
        for pct, rows in [(50, {1: 1, 2: 0}), (50, {1: 0, 2: 0}), (0, {}),
                          (51, {1: 9, 2: 0}), (100, {2: 8})]:
            table = [("", "a", rows), ("unit", "other", {1: 4})]
            t.case(f"cover {pct} {diff} {t.put(lcov(table))}",
                   summary(edits.read_patch(hand), {"job": table}, pct))
    if n >= 5:
        manifest = t.put((HERE / "fixtures/jobs").read_text())
        table = [("", "a", {1: 1, 2: 0}), ("aaa", "a", {1: 2}), ("zzz", "a", {1: 1})]
        report = t.put("TN:\n" + lcov(table))
        t.case(f"cover 60 {diff} {report} {manifest} A",
               summary(edits.read_patch(hand), {"A": table}, 60, {"A": "unit"}))
        t.case(f"cover 0 {diff} {report} {manifest} C", "error 0 unknown-job\n")
        bad = t.put("override X unit\n")
        t.case(f"cover 0 {diff} {report} {bad} X", "error 1 unknown-job\n")
        dup = t.put(lcov([("", "a", {}), ("unit", "a", {})]))
        t.case(f"cover 0 {diff} {dup} {manifest} A", "error 6 pair\n")
    if n >= 6:
        defaults = {"A": "unit", "B": "unit", "C": "smoke", "D": "e2e"}
        tables = {"A": [("", "a", {1: 3, 2: 0})],
                  "B": [("", "a", {1: 7, 2: 1}), ("other", "a", {2: 4})],
                  "C": [("", "z", {2: 0, 9: 0})],
                  "D": [("", "a", {3: 88}), ("", "b/a", {1: 1})]}
        jobs = t.put("".join(f"job {j} {d}\n" for j, d in defaults.items()))
        plan = "".join(f"{j} {t.put(lcov(r))}\n" for j, r in reversed(tables.items()))
        t.case(f"jobs 50 {diff} {jobs} {t.put(plan)}",
               summary(edits.read_patch(hand), tables, 50, defaults))
        t.case(f"jobs 50 {diff} {jobs} {t.put('')}", "error 0 incomplete\n")
    if n >= 7:
        regression(t)
        events = [("A", 2, pair(7, 8)), ("B", 1, pair(0, 1)), ("A", 1, pair(0, 0)),
                  ("A", 2, pair(7, 8)), ("A", 2, pair(1, 0)), ("A", 3, pair(1, 2**32-1)),
                  ("A", 3, [("", "z", {1: 4})]), ("B", 3, []), ("B", 2, pair(1, 1))]
        plan = "".join(f"{j} {v} {t.put(lcov(table))}\n" for j, v, table in events)
        t.case(f"retry 100 retry.diff retry.jobs {t.put(plan)}",
               replay([("f", 4), ("f", 5)], events, 100, {}))
    if n >= 8:
        short = "SF:f\r\nDA:4,123\r\nend_of_record\r\n"
        name = t.put(short)
        cuts = [f"{i} {i}" for i in range(len(short) + 1)]
        cuts.append(" ".join(map(str, range(len(short) + 1))))
        table = [("", "f", {4: 123})]
        for cut in cuts:
            plan = t.put(f"A 1 {name} | {cut}\n")
            t.case(f"blocks 100 retry.diff retry.jobs {plan}",
                   replay([("f", 4), ("f", 5)], [("A", 1, table)], 100, {}))
        bad = t.put(short + "SF:g\nDA:1,1")
        tail = t.put(short.rstrip())
        plan = t.put(f"A 1 a.info | 0 0 4\nA 2 {bad} | 8 19\nA 3 {tail} | 6 13\n")
        t.case(f"blocks 100 retry.diff retry.jobs {plan}",
               replay([("f", 4), ("f", 5)],
                      [("A", 1, pair(1, 0)), ("A", 2, "6 end"), ("A", 3, table)], 100, {}))
    if n >= 9:
        plan = ("A 1 a.info | 4 0 late\nB 1 b.info | 1 0 cancel\n"
                "A 2 a.info | 9 0 skip\nB 2 b.info | 40 0 repeat\n-\n"
                "A 1 retry.info | 2 2 normal\nB 1 b.info | 64 0 normal\n")
        events = [("A", 1, "0 cancel"), ("B", 1, "0 cancel"), ("A", 2, "0 sequence"),
                  ("B", 2, "0 sequence"), ("A", 1, pair(0, 0)), ("B", 1, pair(0, 1))]
        t.case(f"serial 100 retry.diff retry.jobs {t.put(plan)}",
               replay([("f", 4), ("f", 5)], events, 100, {}) + threads.close(6, 98, stale=1, partial=1, discarded=1))
    if n >= 10:
        events = [("A", 1, pair(1, 0)), ("B", 1, pair(0, 1)), ("A", 2, pair(0, 0))]
        headers = ["A 1 a.info", "B 1 b.info", "A 2 retry.info"]
        for delays in [*permutations((0, 2, 4)), (0, 0, 0)]:
            plan = t.put("".join(f"{h} | 64 {d} normal\n" for h, d in zip(headers, delays)))
            peak = one_record_peak(delays, [49]*3)
            answer = replay([("f", 4), ("f", 5)], events, 100, {}) + threads.close(3, peak)
            for op in ["serial", "reverse"]:
                t.case(f"{op} 100 retry.diff retry.jobs {plan}", answer)
        many = t.put(lcov([("x"*180 + str(i), "f", {}) for i in range(21)]))
        plan = t.put(f"A 1 {many} | 4096 0 normal\n")
        # 20 records stage, then the 21st breaks the per-attempt bound.
        t.case(f"serial 100 retry.diff retry.jobs {plan}",
               replay([("f", 4), ("f", 5)], [("A", 1, "102 pending")], 100, {})
               + threads.close(1, 3970, discarded=20))
    if n >= 13:
        # A context-only hunk still uses both ranges, even when the
        # next hunk opens another section of the same file.
        section = "--- a/f\n+++ b/f\n"
        first = section + "@@ -1 +1 @@\n same\n"
        for sides in ("-1 +2", "-2 +1"):
            overlap = first + section + f"@@ {sides} @@\n-old\n+new\n"
            t.case("patch " + t.put(overlap), "error 7 overlap\n")
        adjacent = first + section + "@@ -2 +2 @@\n-old\n+new\n"
        t.case("patch " + t.put(adjacent), "+ f 2\n")
        t.info("TN:bad label\nSF:f\nend_of_record\n", "error 1 test\n")
        t.info("TN:x\nTN:y\nSF:f\nend_of_record\n", "error 2 test\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=("interpreter", "native"))
    p.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = p.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        suite = Suite(Path(tmp))
        cases(suite, args.through)
        if args.through >= 12:
            controls.check(suite.root, args.engine)
        ir = None
        if args.through >= 13:
            threads.add_cases(suite)
            ir = threads.emit(suite.root, run)
        suite.verify(args.engine, ir)
        if ir:
            threads.verify(suite, ir, args.engine, run, compare)
        if args.through >= 11:
            speed.verify(suite.root, args.engine, run, compare)
        print(f"{args.engine} stages 1..{args.through} complete, "
              f"{len(suite.commands)} requests, {len(suite.rust)} Rust comparisons")
