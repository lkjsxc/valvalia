"""Run from the repository root. Use one fresh IR per unique source graph."""
import argparse
import hashlib
import os
from itertools import permutations, product
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from oracle import Board
from season_check import season
from campaign_check import campaign
from advice_check import advice
from explain_check import explanations

HERE = Path(__file__).resolve().parent
TARGET = Path("target/caverelay")
COMPILER = os.environ["VALVALIA_COMPILER"]
TIMEOUT = int(os.environ.get("VALVALIA_CAVERELAY_TIMEOUT", "60"))
if not __debug__:
    raise RuntimeError("run with Python assertions enabled")


def compiler(*argv, data=""):
    proc = subprocess.run([COMPILER, *argv], input=data, capture_output=True,
                          timeout=TIMEOUT, text=True)
    if proc.returncode:
        raise RuntimeError((argv, proc.returncode, proc.stderr, proc.stdout[-200:]))
    return proc.stdout


def emit(root, entry='main.vva'):
    digest = hashlib.sha256(Path(COMPILER).read_bytes())
    digest.update(entry.encode())
    # Both roots use flat sibling modules. Hash the complete transitive graph.
    pending, seen = [root / entry], set()
    while pending:
        source = pending.pop()
        if source in seen:
            continue
        seen.add(source)
        pending.extend(root / (line[4:-1] + ".vva") for line in source.read_text().splitlines()
                       if line.startswith("mod ") and line.endswith(";"))
        digest.update(source.name.encode() + b'\0' + source.read_bytes() + b'\0')
    # Give identical scratch graphs a stable compiler entry path across runs.
    # Only flat .vva siblings are used by these specimens and the pinned peer.
    if root != HERE:
        stable = TARGET / "sources" / digest.hexdigest()
        stable.mkdir(exist_ok=True, parents=True)
        for source in seen:
            copy = stable / source.name
            if not copy.exists():
                shutil.copyfile(source, copy)
            assert copy.read_bytes() == source.read_bytes()
        root = stable
    digest.update(str((root / entry).resolve()).encode())
    path = TARGET / (digest.hexdigest() + ".vvair")
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
            fresh = Path(tmp) / "main.vvair"
            compiler("ir", root / entry, "-o", fresh)
            fresh.replace(path)
    return path


def run(ir, engine, commands, width=1):
    return compiler("run", ir, "--engine", engine, "--grant", "input", "--grant", "out",
                    "--grant", f"threads={width}", data="\n".join(commands) + "\n").splitlines()


class Batch:
    def __init__(self):
        self.commands = []
        self.expected = []
        self.turns = 0

    def add(self, cmd, record):
        self.commands.append(cmd)
        self.expected.append(record)

    def start(self, line):
        self.board = Board(line)
        self.add(line, self.board.record())

    def tick(self, a, b):
        self.board, mask = self.board.advance((a, b))
        self.add(f"T {a} {b}", f"T {a} {b} {mask} {self.board.record()}")
        self.turns += 1

    def fixture(self, name):
        for cmd in (HERE / "fixtures" / name).read_text().splitlines():
            if cmd.startswith("M "):
                self.start(cmd)
            elif cmd == "L":
                self.add(cmd, self.board.legal())
            else:
                assert cmd.startswith("T ")
                self.tick(*map(int, cmd.split()[1:]))

    def verify(self, results):
        assert len(results) == len(self.expected), (len(results), len(self.expected), results[-3:])
        for row, (want, got) in enumerate(zip(self.expected, results)):
            if want != got:
                raise AssertionError(row, self.commands[row], want, got)


def rescue(batch):
    batch.add("S", "E S 0 mission")
    batch.fixture("demo.txt")
    assert batch.board.status == 1 and batch.board.time == 5
    batch.add("T 0 0", "E T 0 terminal")
    count = 0
    for a, b in permutations(range(4), 2):
        for pair in product(range(5), repeat=2):
            batch.start(f"M 4 1 2 {a} 4 {b} 4 0002 0001")
            batch.tick(*pair)
            count += 1
    assert count == 300
    batch.start("M 3 2 4 0 0 5 1 010200 100001")
    for pair in [(2, 1), (5, 4), (6, 3), (6, 6)]:
        batch.add("L", batch.board.legal())
        batch.tick(*pair)
    assert batch.board.status == 2
    batch.start("M 2 1 40 0 12 1 0 02 10")
    for cmd, detail in [
        ("T 0 -1", "T 2 number"), ("T 12 0", "T 1 number"), ("T 0", "T 2 arity"),
        ("M 11 1 4 0 1 1 1 02 10", "M 1 number"), ("M 2 1 41 0 1 1 1 02 10", "M 3 number"),
        ("M 2 1 1 0 1 0 2 02 10", "M 6 occupied"), ("M 2 1 1 0 13 1 2 02 10", "M 5 number"),
        ("M 2 1 1 0 1 1 2 12 10", "M 8 wall"), ("M 2 1 1 0 1 1 2 02 00", "M 9 empty"),
        ("M 2 1 1 0 1 1 2 00 01", "M 8 exit"), ("x" * 1025, "- 0 length"),
    ]:
        batch.add(cmd, "E " + detail)
    batch.add("S", batch.board.record())
    batch.start("M 10 10 40 0 12 99 1 " + "0" * 99 + "2 " + "0" * 99 + "1")
    batch.tick(3, 1)


def cave(batch):
    batch.fixture("cave.txt")
    assert batch.board.status == 3
    for mission, pairs, expected in [
        ("M 4 1 4 0 4 1 4 0402 0100", [(0, 2)], 4),
        ("M 4 1 4 0 4 1 4 0402 0001", [(0, 2), (2, 4)], 0),
        ("M 4 1 4 0 4 2 4 0402 0100", [(9, 11), (9, 11)], 0),
        ("M 4 1 4 0 4 1 0 0002 0100", [(7, 5), (7, 2), (0, 2), (0, 6)], 1),
        ("M 4 1 4 0 4 1 0 0002 0001", [(7, 2), (7, 7), (7, 2)], 0),
        ("M 4 1 4 0 4 1 10 0302 0001", [(7, 0), (7, 0), (7, 2)], 0),
        ("M 3 2 4 2 4 3 1 000002 000001", [(7, 7), (2, 4)], 0),
        ("M 3 2 4 1 1 3 1 040002 000001", [(3, 9), (0, 8)], 0),
        ("M 5 1 4 1 1 3 1 07802 00001", [(4, 4)], 0),
    ]:
        batch.start(mission)
        for pair in pairs:
            batch.add("L", batch.board.legal())
            batch.tick(*pair)
        assert batch.board.status == expected, mission
    for tiles in ("0502", "0602", "5562", "0786"):
        batch.add(f"M 4 1 4 0 3 1 4 {tiles} 0001", "E M 8 pair")


def wrong_version(ir, engine):
    sample = Batch()
    sample.start("M 4 1 4 0 4 1 4 0002 0001")
    sample.tick(2, 2)
    sample.verify(run(ir, engine, sample.commands))
    with tempfile.TemporaryDirectory(dir=TARGET) as scratch:
        root = Path(scratch)
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, root / source.name)
        moves = root / "moves.vva"
        text = moves.read_text()
        marker = "    (x, y)\n"
        assert text.count(marker) == 1
        moves.write_text(text.replace(marker,
            "    (if x == b { a } else { x }, if y == a { b } else { y })\n"))
        actual = run(emit(root), engine, sample.commands)
    try:
        sample.verify(actual)
    except AssertionError as error:
        assert error.args == (1, "T 2 2", "T 2 2 3 S 1 0 0 1 3 0 2 3 0 0001 6",
                              "T 2 2 2 S 1 0 0 0 4 0 2 3 0 0001 7"), error
        print("follow control", error.args)
        return
    raise AssertionError("mutant survived")


def authority(engine):
    control = HERE / "fixtures" / "score.vva"
    with tempfile.TemporaryDirectory(dir=TARGET) as scratch:
        root = Path(scratch)
        positive = root / "main.vva"
        shutil.copyfile(control, positive)
        ir = emit(root)
        for width in (1, 2):
            result = compiler("run", ir, "--engine", engine, "--grant", "out",
                              "--grant", f"threads={width}")
            assert result == "42\n"
        marker = "    assert!(scores[0] + scores[1] == 42);"
        text = control.read_text()
        assert text.count(marker) == 1
        positive.write_text(text.replace(marker, marker + "\n    report(out);"))
        proc = subprocess.run([COMPILER, "check", positive], text=True,
                              capture_output=True, timeout=TIMEOUT)
        expected = (":10:1: E_AUTHORITY function verify exceeds declared authority: "
                    "stdout_write; call path: verify -> report -> stdout_write")
        assert proc.returncode == 1 and expected in proc.stderr, proc
        print("authority twin 42 at widths 1,2; refused", expected)


def tactics(ir, engine):
    batch = Batch()
    counts = advice(batch)
    print("exhaustive trees", len(counts), "total (nodes, leaves)", tuple(map(sum, zip(*counts))))
    for width in (1, 2):
        batch.verify(run(ir, engine, batch.commands, width))
        print(engine, "width", width, len(batch.commands), "records; (nodes, leaves)", counts)
    authority(engine)


def brand(engine):
    with tempfile.TemporaryDirectory(dir=TARGET) as scratch:
        root = Path(scratch)
        for module in ("route", "model"):
            shutil.copyfile(HERE / f"{module}.vva", root / f"{module}.vva")
        source = (HERE / "fixtures" / "brand.vva").read_text()
        main = root / "main.vva"
        main.write_text(source)
        assert compiler("run", emit(root), "--engine", engine, "--grant", "out") == "east\n"
        main.write_text(source.replace("reconstruct(&left, child)", "reconstruct(&right, child)"))
        proc = subprocess.run([COMPILER, "check", main], text=True,
                              capture_output=True, timeout=TIMEOUT)
        assert proc.returncode == 1 and ":17:" in proc.stderr and "E_BRAND " in proc.stderr, proc
        print("brand twin east, refused", proc.stderr.splitlines()[0])


def main():
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 25))
    args = parser.parse_args()
    print(args.engine, "expected cumulative stages 1 through", args.through, flush=True)
    TARGET.mkdir(parents=True, exist_ok=True)
    if args.through >= 5:
        season_ir = emit(HERE, "season.vva")

        def invoke(root, commands, width=1):
            return compiler("run", season_ir, "--engine", args.engine, "--grant", "input",
                            "--grant", "out", "--grant", f"threads={width}",
                            "--grant", f"levels={root}", "--grant", f"store={root}",
                            data="\n".join(commands) + "\n").splitlines()

        if args.through >= 24:
            from transfer_check import transfers
            transfers(TARGET, invoke)
        if args.through >= 23:
            from bracket_check import brackets
            brackets(TARGET, invoke)
        if args.through >= 22:
            from league_check import league
            league(HERE, TARGET, COMPILER, compiler, emit, args.engine, TIMEOUT, invoke)
        if args.through >= 21:
            from archive_check import exchange
            exchange(TARGET, invoke)
        if args.through >= 20:
            from publication_check import recovery
            recovery(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT, invoke)
        if args.through >= 19:
            from publication_check import writers
            writers(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT, invoke)
        if args.through >= 18:
            from segments_check import segments
            segments(TARGET, invoke)
        if args.through >= 17:
            from paired_check import duet
            duet(TARGET, invoke)
        if args.through >= 15:
            from slices_check import slices
            slices(TARGET, invoke)
    if args.through >= 16:
        from fallback_check import policies
        policies(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT)
    if args.through >= 14:
        from journal_check import journal
        journal(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT)
    if args.through >= 13:
        from duo_check import races
        races(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT)
    ir = emit(HERE)
    batch = Batch()
    rescue(batch)
    if args.through >= 2:
        cave(batch)
    if args.through >= 3:
        campaign(batch)
    if args.through >= 4:
        explanations(batch)
    batch.verify(run(ir, args.engine, batch.commands))
    wrong_version(ir, args.engine)
    if args.through >= 4:
        tactics(ir, args.engine)
    if args.through >= 5:
        if args.through >= 6:
            brand(args.engine)
        season(args.through, TARGET, invoke, compiler, emit, args.engine)
    if args.through >= 8:
        from duo_check import partners
        partners(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT)
    if args.through >= 12:
        from duo_check import full_season
        full_season(HERE, TARGET, COMPILER, emit, args.engine, TIMEOUT, invoke)
    print(args.engine, "through", args.through, "PASS", len(batch.commands), "records",
          batch.turns, "ticks including 300 strip cases, complete")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("FAILED partial cumulative run", type(error).__name__, str(error)[:500])
        raise
