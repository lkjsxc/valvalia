"""Cumulative, byte-for-byte checks. Run from the repository root."""
import oracle
import argparse
import itertools
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def call(argv, data=b"", timeout=660):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                          timeout=timeout, check=True).stdout


def same(name, got, want):
    if got != want:
        for i, (a, b) in enumerate(itertools.zip_longest(got.splitlines(True),
                                                        want.splitlines(True))):
            if a != b:
                raise AssertionError(f"{name} line {i + 1}: got {a!r}, expected {b!r}")
        raise AssertionError(name)


class Check:
    def __init__(self, folder, engine):
        self.root = Path(folder)
        self.engine = engine
        self.count = 0
        self.rust = self.root / "reference"
        call(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", self.rust])
        self.command = self.compile(HERE / "main.vva", "main")

    def compile(self, source, stem, grants=GRANTS):
        ir = self.root / (stem + ".vvair")
        call([V, "ir", source, *FLAGS, "-o", ir])
        return self.engine_command(ir, stem, grants)

    def thread_command(self, stem, grant, grants=GRANTS):
        ir = self.root / (stem + ".vvair")
        return self.engine_command(ir, f"{stem}-{grant}", [*grants, "--grant", f"threads={grant}"])

    def engine_command(self, ir, stem, grants):
        if self.engine == "native":
            binary = self.root / stem
            call([V, "build", ir, *FLAGS, *grants, "-o", binary])
            return [binary]
        return [V, "run", ir, *FLAGS, "--engine", self.engine, *grants]

    def refuse_shutdown_drop(self):
        source = self.root / "shutdown/main.vva"
        good = source.read_text()
        abort = "    scan.abort(Vec::new(), &mut out);"
        assert good.count(abort) == 1
        source.write_text(good.replace(abort, ""))
        result = subprocess.run([V, "run", source, *FLAGS, "--engine", self.engine, *GRANTS],
                                input=b"4 8 1,2,3 shuffle\n", capture_output=True, timeout=40)
        line = good[:good.index("pub fn main")].count("\n") + 1
        expected = f"main.vva:{line}:5: E_OBLIGATION cannot drop scan:"
        if result.returncode == 0 or result.stdout or expected not in result.stderr.decode():
            raise AssertionError(("missing shutdown", result.returncode, result.stderr))
        print("empty roll shutdown retired, omitted shutdown refused", expected)

    def expect(self, name, data, expected, rust=False, size=1):
        if rust:
            same(name + " Rust", call([self.rust], data), expected)
        same(name, call(self.command, data), expected)
        self.count += size


def rows(check):
    data = []
    expected = []
    for width in range(1, 9):
        data.append(f"{width} runs\n")
        for y, digits in enumerate(itertools.product(".#", repeat=width)):
            line = "".join(digits)
            data.append(line + "\n")
            spans = "".join(f" {m.start()}-{m.end()}" for m in re.finditer("#+", line))
            expected.append(f"runs {y}{spans}\n")
        data.append("end\n")
        expected.append("end\n")
    check.expect("every row", "".join(data).encode(), "".join(expected).encode(),
                 rust=True, size=510)
    fixtures = HERE / "fixtures"
    check.expect("bad", (fixtures / "bad.in").read_bytes(), (fixtures / "bad.out").read_bytes())
    for data, why in [(b"0\n", "0 header"), (b"4097\n", "3 header"),
                      (b"3\n##\n", "2 width"), (b"1\n..\n", "1 width"),
                      (b"3\n.\xff#\n", "1 byte"), (b"2\n#", "1 eof"),
                      (b"2\ne", "1 eof"), (b"2\nen", "2 eof"),
                      (b"2\nend", "3 eof"), (b"2\nend!\n", "0 byte"),
                      (b"12", "2 eof"), (b"0"*80 + b"1\n", "80 header")]:
        check.expect("invalid", data, f"error 0 {why}\n".encode())

    check.expect("full buffer", b"4096 runs\n" + b"#"*4096 + b"\nend\n",
                 b"runs 0 0-4096\nend\n", rust=True)
    check.expect("refill", b"4096\n" + b"."*4095 + b"x\n", b"error 0 4095 byte\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as folder:
        check = Check(folder, args.engine)
        if args.through >= 12:
            import mistakes
            mistakes.check_all(check, HERE, V, FLAGS, call, same)
        rows(check)
        if args.through >= 2:
            oracle.whole(check, oracle.SHAPES, 4)
        if args.through >= 3:
            for rule in [4, 8]:
                oracle.whole(check, oracle.CORNERS, rule)
        if args.through >= 4:
            for rule in [4, 8]:
                oracle.whole(check, oracle.BRIDGES, rule)
        if args.through >= 5:
            oracle.whole(check, [oracle.SCRATCH, ["#", "."], oracle.SCRATCH], 4)
            prefix = b"3\n#.#\n..#\n"
            prior = b"row 0 0\ngroup 0 0 1 0 0 1 1 4\nrow 1 1\n"
            for suffix, reason in [(b"", "0 eof"), (b"#.x\nend\n", "2 byte"),
                                   (b"###", "3 eof"), (b"#\n", "1 width")]:
                check.expect("abort", prefix + suffix, prior + f"error 2 {reason}\n".encode())
            check.expect("empty", b"3\nend\n", b"end 0 0 0\n")
            if args.engine == "native":
                from pipe_test import interactive
                interactive(check.command, oracle.SCRATCH)
                check.count += 1
        if args.through >= 6:
            for roll, peaks in [(["#", "."] * 201, "1 1 2"),
                                (["#.#.#.#"] * 300 + ["#######"], "8 8 12"),
                                (["#.#", "###", "#.#", "###"], "3 3 4")]:
                result = oracle.replies(roll, 4)
                from metrics import counters
                cost, sizes, balance = counters(roll, [])
                same("hand counted peaks", sizes, f"peaks {peaks}\n")
                result.insert(-1, cost)
                result.insert(-1, sizes)
                runs_count = sum(len(re.findall("#+", row)) for row in roll)
                groups = len(list(oracle.components(roll)))
                same("balance", balance, f"balance {runs_count} {runs_count-groups} {groups} 0\n")
                result.insert(-1, balance)
                header = f"{len(roll[0])} 4 stats"
                data = "\n".join([header, *roll, "end", ""]).encode()
                check.expect("reuse", data, "".join(result).encode())
        if args.through >= 7:
            check.expect("abandon", b"5 4 stats\n#.#.#\n###..\n..x..\nend\n",
                         b"row 0 0\ngroup 0 4 1 0 4 1 5 4\nrow 1 1\n"
                         b"balance 4 2 1 1\nerror 2 2 byte\n")
        if args.through >= 8:
            for rule in [4, 8]:
                oracle.whole(check, [["#..#", "#..#", "....", ".#.."],
                                     ["....", "..#.", "..#.", "...."]], rule, "1,2,3")
                oracle.whole(check, [[".##...#", ".#....#", "..#...."]], rule, "3,5")
            for cuts, pos in [("0", 4), ("2,2", 6), ("4", 4), ("2,1", 6)]:
                check.expect("cut", f"4 4 {cuts}\n".encode(), f"error 0 {pos} cut\n".encode())
        if args.through >= 9:
            import cross_check
            cross_check.square(check, HERE, call, same)
            if args.through >= 10:
                cross_check.protocol(check, HERE, call, same)
            if args.through >= 13:
                import thread_check
                thread_check.compare(check, HERE, call, same)
            if args.through >= 11:
                import speed
                speed.measure(check, call, same)
                speed.reduced(check, HERE, call, same)
            cross_check.exhaustive(check)
        print(f"complete {args.engine} stages 1..{args.through} PASS {check.count} cases")


if __name__ == "__main__":
    main()
