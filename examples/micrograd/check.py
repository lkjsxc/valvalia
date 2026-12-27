"""Check the micrograd example and temporary edits on each engine."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

here = Path(__file__).resolve().parent
compiler = sys.argv[1] if len(sys.argv) > 1 else "target/valvalia"
engine = (here / "engine.vva").read_text()
main = (here / "main.vva").read_text()


def replace(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"expected one occurrence of {before!r}")
    return text.replace(before, after)


def rows(output):
    result = {}
    for line in output.splitlines():
        key, *values = line.split()
        if key in result or not values:
            raise ValueError(line)
        result[key] = list(map(float, values))
    return result


expected = rows((here / "expected").read_text())
completed = 0


def differences(actual):
    if actual.keys() != expected.keys():
        raise ValueError(f"unexpected rows {list(actual)}")
    bad = []
    for name, want in expected.items():
        for i, (x, y) in enumerate(zip(actual[name], want, strict=True)):
            if not (abs(x - y) < 1e-6 if name == "more" else x == y):
                bad.append((name, i, x, y))
    return bad


def run(path, label, wrong=False):
    global completed
    for route in ("interpreter", "native"):
        cmd = [compiler, "run", str(path), "--grant", "out", "--engine", route]
        actual = rows(subprocess.check_output(cmd, text=True))
        bad = differences(actual)
        if wrong:
            if actual["shared"] != [12, 4] or ("shared", 1, 4, 7) not in bad:
                raise ValueError(f"{label} {route} missed shared derivative error {bad}")
            print(label, route, "rejected gradient 4 at value 12")
        elif bad:
            raise ValueError(f"{label} {route} mismatches {bad}")
        else:
            print(label, route, len(actual), "rows matched")
        completed += 1


def refuse(path, filename, site, reason):
    global completed
    source = (path.parent / filename).read_text()
    if source.count(site) != 1:
        raise ValueError(site)
    prefix = source.split(site)[0]
    line = prefix.count("\n") + 1
    column = len(prefix.rsplit("\n", 1)[-1]) + 1
    target = f"{filename}:{line}:{column}: {reason}"
    result = subprocess.run([compiler, "check", str(path)],
                            text=True, capture_output=True)
    if result.returncode != 1 or target not in result.stderr:
        raise ValueError(f"expected {target}, got {result.stderr}")
    print("refused", target)
    completed += 1


def check(work):
    path = work / "main.vva"
    tape = work / "engine.vva"
    (work / "nn.vva").write_bytes((here / "nn.vva").read_bytes())
    path.write_text(main)
    run(here / "main.vva", "linear")
    ordinary = replace(engine, "linear struct Pending", "struct Pending")
    tape.write_text(ordinary)
    run(path, "ordinary")

    # Returning with an existing right update is legal only on the ordinary tape.
    def skip(source):
        return replace(source, "right.accumulate(self);",
                       "if a == b { return; }\n        right.accumulate(self);")

    tape.write_text(skip(ordinary))
    run(path, "ordinary early return", wrong=True)
    tape.write_text(skip(engine))
    refuse(path, "engine.vva", "return;", "E_OBLIGATION cannot drop right: live must-consume obligation")

    # A linear owner cannot protect an update that was never created.
    tape.write_text(replace(engine, "self.binary(a, da, b, db);", """if a == b {
                    Pending::new(a, da).accumulate(self);
                    return;
                }
                self.binary(a, da, b, db);"""))
    run(path, "deduplicated multiply", wrong=True)

    tape.write_text(engine)
    path.write_text(replace(main, "let square = t.mul(x, x);", """let mut other = Tape::new();
    let foreign = other.value(3.0);
    let square = t.mul(x, foreign);"""))
    refuse(path, "main.vva", "t.mul(x, foreign)", "E_BRAND foreign arena handle")


try:
    with TemporaryDirectory() as directory:
        check(Path(directory))
    if completed != 10:
        raise ValueError("incomplete check")
except Exception as error:
    sys.exit(f"failed after {completed}/10 checks, {error}")
print("complete, 10/10 checks, 4 matching runs, 4 numerical rejections and 2 compiler refusals")
