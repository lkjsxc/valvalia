"""Compare complete responses in one batch per engine."""
from oracle import expected, reconstruct
from itertools import product
import negative
import threaded
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TMP = Path("target/cuefade")
TMP.mkdir(parents=True, exist_ok=True)
V = Path(os.environ["VALVALIA_COMPILER"]).absolute()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def fixture(stem):
    root = HERE / "fixtures" / stem
    return root.with_suffix(".txt").read_text(), root.with_suffix(".out").read_text()


def cases(stage):
    yield fixture("show")
    head = "decode 1 4\ntrack a 3\ncue a up 1 1"
    for bad, at in [
        ("", "1 1 missing"), ("decode 17 0", "1 2 channels"),
        ("decode 1 4096", "1 3 last"), ("decode 16 512", "1 3 frames"),
        ("decode 1 0\ntrack a 2\ntrack a 1", "3 2 duplicate"),
        (head + " 1 50", "3 6 duplicate"), (head+"777", "3 5 level"),
        (head[:-1]+"-1", "3 5 level"), (head[:-3]+"2 1", "3 4 channel"),
        (head+"\ncue no up 1 0", "4 2 track"), (head+"\ncue a up 1 3", "4 3 duplicate"),
        (head+"\ngo 0 bad", "4 3 cue"), (head+"\ngo 0 up 1000001", "4 4 duration"),
        (head+"\ngo 3 up\ngo 2 up", "5 2 order"), (head+"\ngo 5 up", "4 2 tick"),
        (head+"\ntrack b 2", "4 1 section"), (head+"\ngo 0 up"*513, "516 1 events"),
        ("decode 1 0\n"+"".join(f"track t{i} 0\n" for i in range(9)), "10 1 tracks"),
        (head+"".join(f"\ncue a x{i} 1 0" for i in range(128)), "131 1 cues"),
    ]:
        yield bad, f"error {at}\n"

    if stage >= 2:
        start = "play 2 2\ntrack key snap\ncue key A 1 7 2 11\ncue key B 2 0"
        for events in ("", "\ngo 1 A\ngo 2 B", "\ngo 0 B\ngo 0 A 0"):
            yield start + events, expected(start + events)
        yield ("decode 1 1\ntrack key length\ncue key A 1 0\ngo 0 A",
               "show 1 1\ntrack key 3\ncue key A 1 0\ngo 0 A 3\n")

    if stage >= 3:
        template = "play 1 6\ntrack key length\ncue key A 1 100\ncue key B 1 0\n"
        for log in ("go 0 A\ngo 3 B", "go 0 A 0\ngo 1 B 6", "go 0 A 1000000", "go 4 A 4"):
            yield template + log, expected(template + log)

    if stage >= 4:
        source, answer = fixture("interrupt")
        if expected(source) != answer:
            raise ValueError("interruption fixture disagrees with exact segments")
        yield source, answer
        for log in ("go 0 A 0\ngo 0 B 2", "go 0 A\ngo 1 B 3\ngo 2 A 1", "go 2 A\ngo 2 B"):
            source = "play 1 4\ntrack key 3\ncue key A 1 100\ncue key B 1 0\n" + log
            yield source, expected(source)

    if stage >= 5:
        mix = ("play 1 5\ntrack one 0\ntrack two 0\ncue one A 1 100\ncue two B 1 100\n"
               "cue one off 1 0\ncue two low 1 0\n")
        for log in ("go 0 B\ngo 1 A\nrelease 2 one 1\nrelease 2 one 1\nrelease 4 two 1",
                    "go 0 low\ngo 0 off\nrelease 1 one 1",
                    "go 0 A 4\ngo 0 B\ngo 2 off 2\nrelease 2 two 1",
                    "go 0 B 4\nrelease 2 two 1\ngo 2 B 2"):
            yield mix + log, expected(mix + log)
        yield mix + "release 0 no 1", "error 8 3 track\n"

    if stage >= 6:
        cover = (HERE / "fixtures/cover.txt").read_text()
        yield cover, expected(cover)
        for log in ("manual 0 1 0\ngo 0 A\nclear 3 1", "black 0 1\nmanual 1 1 3\nblack 2 0",
                    "clear 0 1\nmanual 1 1 0\nmanual 1 1 255\nclear 1 1"):
            source = mix + log
            yield source, expected(source)
        yield mix + "manual 1 1 256", "error 8 4 level\n"
        yield mix + "black 1 2", "error 8 3 flag\n"

    if stage >= 7:
        trace = cover.replace("play", "trace").replace("go 4", "inspect 4 1\ngo 4")
        trace += "inspect 8 2\ninspect 8 1\ninspect 9 1\n"
        yield trace, expected(trace)
        again = mix.replace("play", "trace") + (
            "inspect 0 1\ngo 1 A\ngo 2 off\ninspect 2 1\nrelease 3 one 1\n"
            "go 3 off\ninspect 3 1\ngo 4 low\ninspect 5 1")
        yield again, expected(again)
        # Exhaust the two-command alphabet both at one tick and a tick apart.
        tiny = ("trace 1 2\ntrack a 2\ntrack b 1\ncue a x 1 0\ncue a y 1 3\n"
                "cue b z 1 3\ncue b v 1 0\n")
        ops = ["go {} x", "go {} y", "go {} z", "go {} v",
               "release {} a 1", "release {} b 1", "manual {} 1 0", "black {} 1"]
        for first, second, tick in product(ops, ops, (0, 1)):
            src = tiny + first.format(0) + "\n" + second.format(tick) + "\ninspect 2 1"
            yield src, expected(src)

    if stage >= 8:
        jump = cover.replace("play", "jump")
        for t in (9, 3, 2, 1, 4, 0, 6, 5, 8, 7, 2, 9):
            jump += f"seek {t}\n"
        yield jump, expected(jump)
        long = ("jump 1 6\ntrack key 1000000\ncue key a 1 255\ngo 0 a\n"
                "manual 2 1 255\nclear 6 1\nseek 6\nseek 5\nseek 4\nseek 3")
        yield long, expected(long)
        yield long + "\nseek 7", "error 11 2 tick\n"
        yield long + "\ngo 3 a", "error 11 1 section\n"

    if stage >= 9:
        revision = trace.replace("trace", "edit").replace("go 0 top", "cue side spare 1 2\ngo 0 top")
        for change in ("key top 2 100", "key dark 2 22", "side hold 1 0 2 255",
                       "side spare 1 33", "side half 1 12 1 17", "key hold 1 5"):
            src = revision + "replace " + change
            yield src, expected(src)

    if stage >= 10:
        for cut, slots, reverse, retry in [(1, 2, 1, 1), (4, 4, 0, 0), (12, 1, 1, 0)]:
            src = trace.replace("trace 2 9", f"block 2 9 {cut} {slots} {reverse} {retry}")
            yield src, expected(src)
        silent = ("block 2 9 2 2 1 1\ntrack l 0\ntrack r 0\ncue l h 1 55 2 44\n"
                  "cue r b 2 88\ngo 0 h\ngo 0 b\nrelease 1 l 1\ngo 8 h\ninspect 9 1")
        yield silent, expected(silent)
        yield silent.replace("2 2 1 1", "0 2 1 1"), "error 1 4 cut\n"

    if stage >= 11:
        edge = ("block 16 3 2 1 0 0\n" + "".join(f"track n{i} 2\n" for i in range(8))
                + "cue n3 x 16 10\ncue n4 y 1 4\ncue n7 z 16 9\ngo 0 x\ngo 0 y\ngo 0 z")
        for mode in ("scan", "active"):
            for data in (trace.replace("trace 2 9", "block 2 9 3 2 0 0"), edge):
                src = data.replace("block", mode)
                yield src, expected(src)

    if stage >= 13:
        yield from threaded.cases()


def run(cmd, data=b""):
    return subprocess.run(cmd, input=data, check=True, stdout=subprocess.PIPE,
                          timeout=120).stdout


def compare(name, pairs, output):
    chunks = output.decode().split(".\n")
    if chunks.pop() or len(chunks) != len(pairs):
        raise ValueError(f"{name} got {len(chunks)} replies for {len(pairs)} cases")
    for i, ((source, expected), actual) in enumerate(zip(pairs, chunks)):
        if expected != actual:
            raise ValueError(f"{name} case {i}\n{source}\nexpected {expected!r}\nreceived {actual!r}")
        if source.startswith(("trace ", "block ", "parallel ", "edit ")) and not expected.startswith("error"):
            reconstruct(source, actual)
    if any(s.startswith("parallel ") for s, _ in pairs):
        count = threaded.crosscheck(pairs, chunks)
        print(f"{name} serial/parallel comparisons={count}")
    print(f"{name} expected={len(pairs)} completed={len(chunks)} missing=0")


class Check:
    def __init__(self, engine, stage, pairs):
        self.completed = 0
        self.engine = engine
        self.stage = stage
        self.pairs = pairs
        self.widths = threaded.WIDTHS if stage >= 13 else ()
        self.expected = len(pairs) * max(1, len(self.widths))
        if stage >= 12:
            self.expected += 12
        if engine == "native":
            self.expected += len(self.widths) * len(threaded.SAMPLE_SLOTS) * threaded.COPIES

    def compare(self, cmd, data, label):
        output = run(cmd, data)
        compare(label, self.pairs, output)
        self.completed += len(self.pairs)

    def check(self):
        data = "\n%\n".join(s for s, _ in self.pairs).encode()
        if not 1 <= len(self.pairs) <= 256 or len(data) > 262144:
            raise ValueError("test batch outside input limits")
        (TMP / "batch.txt").write_bytes(data)
        (TMP / "expected.txt").write_text("".join(e+".\n" for _, e in self.pairs))
        run(["rustc", "--edition=2024", "-O", HERE / "compare.rs", "-o", TMP / "compare"])
        compare("rust", self.pairs, run([TMP / "compare"], data))
        source = HERE / "main.vva"
        if self.widths:
            ir = TMP / "show.vvair"
            run([V, "ir", source, *FLAGS, "-o", ir])
            threaded.verify_ir(ir)
            for width in self.widths:
                options = [*FLAGS, *GRANTS, "--grant", f"threads={width}"]
                cmd = [V, "run", ir, *options, "--engine", self.engine]
                self.compare(cmd, data, f"{self.engine} grant={width}")
                if self.engine == "native":
                    binary = TMP / f"sample-{width}"
                    run([V, "build", ir, *options, "-o", binary])
                    for slots in threaded.SAMPLE_SLOTS:
                        threaded.sample(binary, TMP, width, slots)
                        self.completed += threaded.COPIES
        else:
            cmd = [V, "run", source, *FLAGS, "--engine", self.engine, *GRANTS]
            self.compare(cmd, data, self.engine)
        if self.stage >= 12:
            negative.run_pairs(V, FLAGS, self.engine, TMP)
            self.completed += 12
        if self.completed != self.expected:
            raise ValueError("incomplete check")

    def totals(self):
        n = self.completed
        return f"expected={self.expected} completed={n} results={n} missing={self.expected-n}"


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=("interpreter", "native"))
    p.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = p.parse_args()
    suite = Check(args.engine, args.through, list(cases(args.through)))
    try:
        suite.check()
    except Exception as error:
        print(f"failed through={args.through} {suite.totals()} reason={error}", file=sys.stderr)
        raise
    print(f"complete through={args.through} {suite.totals()}")
