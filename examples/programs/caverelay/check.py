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


# A case ID denotes one complete comparison group, including its controls.
CASES = {
    1: ("rescue", "follow"), 2: ("cave",), 3: ("campaign",),
    4: ("explanations", "tactics"), 5: ("pack",), 6: ("brand", "plans"),
    7: ("interruptions",), 8: ("partners",), 9: ("history",), 10: ("audit",),
    11: ("edits",), 12: ("challenges", "full_season"), 13: ("races",),
    14: ("journal",), 15: ("slices",), 16: ("policies",), 17: ("duet",),
    18: ("segments",), 19: ("writers",), 20: ("recovery",), 21: ("exchange",),
    22: ("league",), 23: ("brackets",), 24: ("transfers",), 25: ("selection",),
    26: ("sync_errors",),
    27: ("interrupted_delivery",),
    28: ("ranked_pages",),
    29: ("roster",),
    30: ("expansion",),
    31: ("turn_errors",),
    32: ("shared_search",),
    33: ("sealed_scores",),
    34: ("spend_checks",),
    35: ("rejoin",),
    36: ("rebuild",),
    37: ("award",),
    38: ("origins",),
    39: ("lost_reply",),
    40: ("views",),
    41: ("windows",),
    42: ("branch_loans",),
    43: ("frames",),
    44: ("batches",),
    45: ("split_replay",),
    46: ("scale",),
    47: ("phases",),
    48: ("reduction",),
    49: ("overlay",),
}
SAMPLE = ("rescue/no-mission", "rescue/demo-start", "rescue/limit40")


def selected(stage, cumulative):
    stages = range(1, stage + 1) if cumulative else [stage]
    return SAMPLE + tuple(name for n in stages for name in CASES[n])


def account(expected, completed):
    assert len(set(expected)) == len(expected)
    assert sorted(expected) == sorted(completed), (expected, completed)


def selection():
    legacy = """rescue follow cave campaign explanations tactics pack brand plans interruptions
        partners history audit edits challenges full_season races journal slices policies duet
        segments writers recovery exchange league brackets transfers""".split()
    continuation = """selection sync_errors interrupted_delivery ranked_pages roster expansion
        turn_errors shared_search sealed_scores spend_checks rejoin rebuild award
        origins lost_reply views windows branch_loans frames batches split_replay scale phases reduction overlay""".split()
    inventory = SAMPLE + tuple(legacy + continuation)
    account(inventory, selected(max(CASES), True))
    assert list(CASES) == list(range(1, max(CASES) + 1))
    for stage in CASES:
        own = CASES[stage] if stage < 25 else (continuation[stage - 25],)
        account(SAMPLE + own, selected(stage, False))
        account(selected(stage-1, True) + own, selected(stage, True))
    try:
        account(inventory, [name for name in inventory if name != "journal"])
    except AssertionError:
        print("missing journal refused, inventory", len(inventory))
        return
    raise AssertionError("omitted journal counted")


def sample(engine):
    batch = Batch()
    batch.add("S", "E S 0 mission")
    batch.start((HERE / "fixtures/demo.txt").read_text().splitlines()[0])
    batch.start("M 2 1 40 0 12 1 0 02 10")
    batch.verify(run(emit(HERE), engine, batch.commands))
    assert len(batch.commands) == len(SAMPLE)


def execute(stage, name, engine):
    from functools import lru_cache

    @lru_cache(maxsize=1)
    def season_ir():
        return emit(HERE, "season.vva")

    def invoke(root, commands, width=1):
        return compiler("run", season_ir(), "--engine", engine, "--grant", "input",
                        "--grant", "out", "--grant", f"threads={width}",
                        "--grant", f"levels={root}", "--grant", f"store={root}",
                        data="\n".join(commands) + "\n").splitlines()

    common = (HERE, TARGET, COMPILER, emit, engine, TIMEOUT)
    if name in ("rescue", "cave", "campaign", "explanations"):
        batch = Batch()
        {"rescue": rescue, "cave": cave, "campaign": campaign,
         "explanations": explanations}[name](batch)
        batch.verify(run(emit(HERE), engine, batch.commands))
        print(name, len(batch.commands), "records", batch.turns, "turns")
    elif name == "follow":
        wrong_version(emit(HERE), engine)
    elif name == "tactics":
        tactics(emit(HERE), engine)
    elif name == "brand":
        brand(engine)
    elif name in ("partners", "races", "full_season"):
        import duo_check
        getattr(duo_check, name)(*common, *([invoke] if name == "full_season" else []))
    elif stage <= 12:
        season(stage, TARGET, invoke, compiler, emit, engine)
    elif name == "journal":
        from journal_check import journal
        journal(*common)
    elif name == "policies":
        from fallback_check import policies
        policies(*common)
    elif name in ("recovery", "writers"):
        import publication_check
        getattr(publication_check, name)(*common, invoke)
    elif name == "league":
        from league_check import league
        league(HERE, TARGET, COMPILER, compiler, emit, engine, TIMEOUT, invoke)
    elif name == "sync_errors":
        from sync_check import sync_errors
        sync_errors(*common)
    elif name == "interrupted_delivery":
        from sync_check import interrupted_delivery
        interrupted_delivery(*common)
    elif name == "ranked_pages":
        from ranked_check import ranked_pages
        ranked_pages(*common, invoke)
    elif name == "roster":
        from fallback_check import roster
        roster(*common)
    elif name == "expansion":
        from plan_check import expansion
        expansion(*common, invoke)
    elif name == "turn_errors":
        from sync_check import turn_errors
        turn_errors(*common)
    elif name == "shared_search":
        from paired_check import shared_search
        shared_search(*common, invoke)
    elif name == "sealed_scores":
        from sync_check import sealed_scores
        sealed_scores(*common)
    elif name == "spend_checks":
        from contract_check import spend_checks
        spend_checks(*common, invoke)
    elif name == "rejoin":
        from sync_check import rejoin
        rejoin(*common)
    elif name == "rebuild":
        from transfer_check import rebuild
        rebuild(*common, invoke)
    elif name == "award":
        from sync_check import award
        award(*common)
    elif name == "origins":
        from transfer_check import origins
        origins(*common, invoke)
    elif name == "lost_reply":
        from transfer_check import lost_reply
        lost_reply(*common, invoke)
    elif name == "views":
        from view_check import views
        views(*common, invoke)
    elif name == "windows":
        from view_check import windows
        windows(*common, invoke)
    elif name == "branch_loans":
        from view_check import branch_loans
        branch_loans(*common, invoke)
    elif name == "frames":
        from frame_check import frames
        frames(*common, invoke)
    elif name == "batches":
        from frame_check import batches
        batches(*common, invoke)
    elif name == "split_replay":
        from work_check import split_replay
        split_replay(*common, invoke)
    elif name == "scale":
        from measure_check import scale
        scale(*common, invoke)
    elif name == "phases":
        from measure_check import phases
        phases(*common, invoke)
    elif name == "reduction":
        from measure_check import reduction
        reduction(*common, invoke)
    elif name == "overlay":
        from measure_check import overlay
        overlay(*common, invoke)
    elif name == "selection":
        selection()
    else:
        modules = {"slices": "slices", "duet": "paired", "segments": "segments",
                   "exchange": "archive", "brackets": "bracket", "transfers": "transfer"}
        getattr(__import__(modules[name] + "_check"), name)(TARGET, invoke)


def main():
    import time
    start = time.monotonic()
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in ("stage", "through"):
        group.add_argument("--" + mode, type=int, choices=CASES)
    args = parser.parse_args()
    last = args.stage or args.through
    expected = selected(last, args.through is not None)
    completed = []
    print(args.engine, "expected", *expected)
    try:
        TARGET.mkdir(parents=True, exist_ok=True)
        sample(args.engine)
        completed.extend(SAMPLE)
        for stage in range(1, last + 1) if args.through else [last]:
            for name in CASES[stage]:
                execute(stage, name, args.engine)
                completed.append(name)
        account(expected, completed)
    except BaseException as exc:
        print("expected", expected, "completed", completed, "results", len(completed),
              "failed", type(exc).__name__, str(exc)[:500])
        raise
    print(args.engine, "expected", len(expected), "completed", *completed,
          "results", len(completed), "complete wall", time.monotonic() - start)


if __name__ == "__main__":
    main()
