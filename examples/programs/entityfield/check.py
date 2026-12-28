"""Compare a single batched invocation with two independent serial models."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile

from reference import simulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / "target"


def compare(label, expected, actual):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    "expected", label, n=1)
        raise SystemExit("".join(diff)[:1500])


def run(cmd, text=""):
    return subprocess.run(cmd, cwd=ROOT, input=text.encode(), stdout=subprocess.PIPE,
                          check=True, timeout=240).stdout.decode()


def replay_cases():
    script = (HERE / "fixtures/10.replay").read_text()
    chunks = script.split("tick\n")
    assert len(chunks) == 11 and chunks[-1] == ""
    full = simulate(script + "save\n")
    for i in range(11):
        head = "".join(part + "tick\n" for part in chunks[:i])
        tail = script[len(head):]
        snapshot = simulate(head + "save\n").splitlines(True)[-1]
        compare(f"split {i}", full, simulate(head + "reset\n" + snapshot + tail + "save\n"))
        # Every engine emits the exact image used as input for the suffix.
        # Loading it also has to be idempotent under reserialization.
        yield "reset\n" + head + "save\nreset\n" + snapshot + "save\n" + tail + "save\n"
    queued = (HERE / "fixtures/10.queued").read_text()
    image = simulate(queued).splitlines(True)[-1]
    yield "reset\n" + image + "save\ntick\naudit\n"


def errors():
    samples = [
        ("tick 1", "extra"), ("v 0 5", "short"), ("mass 0 0", "range"),
        ("p 0 -101 3", "range"), ("v 0 4 x", "integer"), ("plan 2", "extra"),
        ("load 2", "version"), ("load 1 0 1 1 257", "count"),
        ("load 1 0 1 1 1 -1 0", "free"), ("load 1 0 1 1 1 0 1 0", "free"),
        ("load 1 0 1 1 1 0 0 1 256 0 0", "orphan"),
        ("load 1 0 1 1 1 0 0 2 0 0 0 0 0 0", "duplicate"),
        ("load 1 0 1 1 0 0 0 0 0 0 0 0 0 0", "extra"),
    ]
    before = "new\np 0 1 2\n"
    return ("reset\n" + before + "".join(line + "\n" for line, _ in samples) + "state\n",
            simulate(before) + "".join(f"error {why}\n" for _, why in samples)
            + simulate(before + "state\n").split("\n", 1)[1])


def check(args, temp):
    files = sorted(f for f in (HERE / "fixtures").iterdir() if int(f.name[:2]) <= args.through)
    text = "".join("reset\n" + f.read_text() for f in files)
    if args.through >= 10:
        text += "".join(replay_cases())
    expected = simulate(text)
    matched = len(expected.splitlines())
    rust = temp / "serial"
    run(["rustc", "--edition=2021", HERE / "oracle.rs", "-o", rust])
    compare("rust", expected, run([rust], text))
    command = [os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva",
               "--engine", args.engine, "--grant", "input", "--grant", "out"]
    if args.through >= 10:
        bad_input, diagnostics = errors()
        text += bad_input
        expected += diagnostics
    (temp / "expected").write_text(expected)
    compare(args.engine, expected, run(command, text))
    if args.through >= 11:
        from speed import measure
        measure(command, rust, run, compare)
    if args.through >= 12:
        from refusals import check_probes
        check_probes(args.engine, temp, run)
    if args.through >= 13:
        from parallel import verify_threads, observe_native
        verify_threads(command, rust, run, compare)
        if args.engine == "native":
            observe_native(command, temp, run, compare)
    if args.through >= 2:
        # Re-run one fixture with just the reverse lookup repair omitted.
        for source in HERE.glob("*.vva"):
            code = source.read_text()
            if source.name == "store.vva":
                repair = "self.sparse[slot(moved)] = index;"
                assert code.count(repair) == 1
                code = code.replace(repair, "")
            (temp / source.name).write_text(code)
        command[2] = temp / "main.vva"
        case = (HERE / "fixtures/02.repair").read_text()
        good = simulate(case)
        bad = run(command, case)
        if "v 2 5 6\n" not in good or bad == good:
            raise SystemExit("missing mutation witness")
        compare("missing sparse repair", good.replace("v 2 5 6\n", "v 2 -\n"), bad)
        print(f"{args.engine} mutant failed as expected, v 2 5 6 became v 2 -")
    print(f"PASS {args.engine} through {args.through}, {len(files)} cases, "
          f"{matched} records agree with Python and Rust, "
          f"{len(expected.splitlines()) - matched} diagnostic fixture records")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        check(parser.parse_args(), Path(tmp))
