"""Cumulative script comparisons. All temporary sources stay under target."""
import argparse
import difflib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import ownership
import speed
import threads
from oracle import Position, VALUES, delivery_log, divide, material, name, replay, report

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"])
RUST = shutil.which("rustc") or Path.home() / ".cargo/bin/rustc"


def run(cmd, data="", timeout=240):
    result = subprocess.run(cmd, input=data, text=True, stdout=subprocess.PIPE,
                            cwd=ROOT, timeout=timeout)
    result.check_returncode()
    return result.stdout


def witness(work):
    # Use the same parser with Rust's own type checker and standard library.
    for path in HERE.glob("*.vva"):
        src = path.read_text()
        src = src.replace("linear struct", "struct")
        if path.stem == "rounds":
            start = src.index("    std::slice::par_for_each(")
            end = src.index("\n}", start)
            src = src[:start] + """
    std::thread::scope(|scope| {
        for (index, state) in workers.iter_mut().enumerate() {
            scope.spawn(move || {
                let lane = if reverse { 1 - index } else { index };
                worker::compute(state, root, plan, lane);
            });
        }
    });""" + src[end:]
        if path.stem == "main":
            src = src.split("pub fn main(")[0] + """
struct Stdin;
struct Stdout;
impl Stdin {
    fn read(&mut self, bytes: &mut [u8]) -> std::io::Result<usize> {
        std::io::Read::read(&mut std::io::stdin(), bytes)
    }
}
impl Stdout {
    fn write(&mut self, bytes: &[u8]) {
        std::io::Write::write_all(&mut std::io::stdout(), bytes).unwrap();
    }
}
fn main() { stream(&mut Stdin, &mut Stdout); }
"""
        (work / path.with_suffix(".rs").name).write_text(src)
    exe = work / "rust"
    run([RUST, "--edition=2021", "-Awarnings", "-O", work / "main.rs", "-o", exe])
    return exe


def compare(label, expected, got):
    if got != expected:
        diff = difflib.unified_diff(expected.splitlines(True), got.splitlines(True),
                                    "expected", label, n=1)
        raise AssertionError("".join(diff)[:2000])


def fixtures(stage):
    root = HERE / "fixtures"
    data = (root / "positions.in").read_text()
    expected = (root / "positions.out").read_text()
    if stage >= 2:
        for fen in (root / "geometry").read_text().splitlines():
            b = Position.parse(fen)
            data += f"position {fen}\nattacks w\nattacks b\ncandidates\n"
            expected += fen + "\n"
            for white in [True, False]:
                expected += " ".join(sorted(map(name, b.attacks(white)))) + "\n"
            expected += " ".join(sorted(b.candidates())) + "\n"
    if stage >= 3:
        for row in (root / "traces").read_text().splitlines():
            fen, moves = row.split("|")
            states = [Position.parse(fen)]
            data += f"position {fen}\ntrace {moves}\n"
            expected += fen + "\n" + fen + "\n"
            for m in moves.split():
                assert m in states[-1].candidates()
                states.append(states[-1].child(m))
                expected += "> " + states[-1].fen() + "\n"
            for b in reversed(states[:-1]):
                expected += "< " + b.fen() + "\n"
        data += "trace e8e7 h8h7\n"
        expected += f"{fen}\n> {states[1].fen()}\n< {fen}\ninvalid\n"
    if stage >= 4:
        for file in ("geometry", "special"):
            for fen in (root / file).read_text().splitlines():
                b = Position.parse(fen)
                moves = b.legal()
                data += f"position {fen}\nlegal\n"
                expected += fen + "\n" + " ".join(moves) + "\n"
                for m in moves:
                    if len(m) > 4 or m[2:] == b.target or m in b.castles():
                        data += f"trace {m}\n"
                        expected += f"{fen}\n> {b.child(m).fen()}\n< {fen}\n"
    if stage >= 5:
        for i, row in enumerate((root / "count").read_text().splitlines()):
            limit, fen = row.split(" ", 1)
            b = Position.parse(fen)
            data += "position " + fen + "\n"
            expected += fen + "\n"
            for depth in range(int(limit) + 1):
                answer = divide(b, depth)
                if i == 0:
                    assert answer.endswith(f"total {[1, 20, 400, 8902][depth]}\n")
                data += f"count {depth}\n"
                expected += answer
            data += "trace\n"
            expected += fen + "\n"
        data += "count 6\ncount -1\n"
        expected += "error 0 depth\n" * 2
    if stage >= 6:
        for row in (root / "search").read_text().splitlines():
            depth, fen = row.split(" ", 1)
            b = Position.parse(fen)
            data += f"position {fen}\nmaterial\nreference {depth}\ntrace\n"
            expected += fen + "\n"
            for sq in sorted(b.cells, key=lambda a: a[::-1]):
                p = b.cells[sq]
                if p.isupper() == b.white:
                    expected += f"{name(sq)} {VALUES[p.lower()]}\n"
            expected += f"balance {material(b)}\n{report(b, int(depth))}\n{fen}\n"
            if stage >= 7:
                ties = fen.startswith("7k/8/8/8/8/8/8/K7 ")
                if ties:
                    data += "stats\n"
                    expected += "nodes 13 cutoffs 0 hits 0 collisions 0\n"
                data += f"prune {depth}\ntrace\n"
                expected += f"{report(b, int(depth))}\n{fen}\n"
                if ties:
                    data += "stats\n"
                    expected += "nodes 9 cutoffs 2 hits 0 collisions 0\n"
    if stage >= 8:
        data += "table 4097\ntable 1\n"
        expected += "error 0 capacity\ntable 1\n"
        key = None
        for fen in (root / "collisions").read_text().splitlines():
            b = Position.parse(fen)
            data += f"position {fen}\ncached 0\nstats\n"
            new = fen.split()[:4]
            hit = int(key == new)
            collision = int(key is not None and not hit)
            expected += f"{fen}\n{report(b, 0)}\nnodes 1 cutoffs 0 hits {hit} collisions {collision}\n"
            key = new
        for size in (0, 1, 64):
            data += f"table {size}\n"
            expected += f"table {size}\n"
            for d in [1, 1, 2, 2, 1]:
                data += f"cached {d}\ntrace\n"
                expected += f"{report(b, d)}\n{fen}\n"
                if size:
                    data += f"cached {d}\nstats\n"
                    expected += report(b, d) + "\nnodes 1 cutoffs 0 hits 1 collisions 0\n"
    if stage >= 9:
        data += "go 0\n"
        expected += "error 0 depth\n"
        for order in ["normal", "reverse"]:
            data += f"schedule {order}\n"
            expected += f"schedule {order}\n"
            for i, row in enumerate((root / "rounds").read_text().splitlines()):
                depth, fen = row.split(" ", 1)
                b = Position.parse(fen)
                if i == 1:
                    assert b.legal() == ["h8g8"]
                data += f"position {fen}\ngo {depth}\ntrace\n"
                expected += fen + "\n"
                for d in range(1, int(depth) + 1):
                    expected += report(b, d) + "\n"
                expected += fen + "\n"
                if i == 1:
                    data += "go 1\ngo 1\nstats\n"
                    expected += (report(b, 1) + "\n") * 2
                    expected += "nodes 2 cutoffs 0 hits 1 collisions 0\n"
    if stage >= 11:
        # The opening divide is already in stage 5. Also check all twenty
        # endgame answers and require every post-prime root hit.
        for label, commands, answers in speed.cases():
            if label != "opening":
                data += commands
                expected += answers
    if stage >= 13:
        data += ("z" * 4100) + "\r\ntrace a1a2 b3f0"
        expected += "error 0 command\nerror 8 rank\n"
    return data, expected


def verify(label, expected, got):
    compare(label, expected, got)
    for row in got.splitlines():
        if row.count("/") == 7 and not row.startswith((">", "<")):
            current = Position.parse(row)
        if row.startswith("depth "):
            replay(current, row)


def emit(source, dest):
    run([V, "ir", source, "--no-store", "--library-dir", V.parent / "library", "-o", dest])
    assert dest.read_bytes().startswith(b"valvalia-ir 1")
    return dest


def runner(ir, engine):
    return [V, "run", ir, "--no-store", "--library-dir", V.parent / "library",
            "--engine", engine, "--grant", "input", "--grant", "out"]


def mutant(work, engine, script, expected):
    scratch = work / "mutant"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    src = scratch / "publish.vva"
    source = src.read_text()
    guard = '    if tag.id != cursor.id {\n        return Some("obsolete");\n    }\n'
    assert source.count(guard) == 1
    src.write_text(source.replace(guard, ""))
    wrong = emit(scratch / "main.vva", work / "wrong.vvair")
    got = run(runner(wrong, engine), script)
    try:
        verify("no ID check", expected, got)
    except AssertionError:
        compare("mutant output", (HERE / "fixtures/replacement.wrong").read_text(), got)
        print("no ID check rejected for exact difference", *got.splitlines()[4:], sep="\n")
    else:
        raise AssertionError("stale result accepted by oracle")


def check(args, work):
    rust = witness(work)
    ir = emit(HERE / "main.vva", work / "main.vvair")
    cmd = runner(ir, args.engine)
    total = 0
    if args.speed_only:
        return speed.measure(run, verify, cmd, rust, args.engine)
    if args.through >= 13:
        total += threads.check(run, verify, work, V, ir, args.engine, cmd, rust)
        text = (HERE / "fixtures/retention.in").read_text()
        b = Position.parse(text.splitlines()[0].split(" ", 1)[1])
        output = (b.fen() + "\nheld 0 2 1\nreleased 0\nerror 0 handle\nerror 0 handle\n"
                  "held 1 2 1\npublish 2 1\n" + report(b, 1) + "\nheld 2 2 2\nreleased 1\n"
                  "publish 2 2\n" + report(b, 2) + "\nerror 7 file\nerror 1 handle\n"
                  "error 1 capacity\nerror 0 depth\nerror 0 depth\nerror 0 command\n")
        verify("rust", output, run([rust], text))
        verify(args.engine, output, run(cmd, text))
        total += len(output.splitlines())
        if args.threads_only:
            return total
    if args.through >= 12:
        ownership.check(work, V, args.engine, RUST, run)
    if args.through >= 10:
        for case in ["replacement", "deliveries"]:
            script = (HERE / f"fixtures/{case}.in").read_text()
            log = "".join(s + "\n" for s in delivery_log(script))
            if case == "replacement":
                compare("prediction", (HERE / "fixtures/replacement.out").read_text(), log)
            verify("rust", log, run([rust], script))
            verify(args.engine, log, run(cmd, script))
            total += len(log.splitlines())
            if case == "replacement":
                print("correct", *log.splitlines()[4:], sep="\n")
                mutant(work, args.engine, script, log)
    data, expected = fixtures(args.through)
    verify("rust", expected, run([rust], data))
    verify(args.engine, expected, run(cmd, data))
    return total + len(expected.splitlines())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, choices=range(1, 14), default=13)
    focus = parser.add_mutually_exclusive_group()
    focus.add_argument("--speed-only", action="store_true")
    focus.add_argument("--threads-only", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("enable Python assertions")
    if args.threads_only and args.through != 13:
        parser.error("--threads-only needs stage 13")
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            count = check(args, Path(tmp))
    except Exception as e:
        print(f"failed {args.engine} through {args.through}, 0 complete runs, {e}")
        raise
    scope = "three speed cases" if args.speed_only else f"stages 1..{args.through}"
    if args.threads_only:
        scope = "thread schedules"
    print(f"complete {args.engine} + Rust, {scope}, {count} output rows")
