"""Independent span and line selection checks. Run from the repository root."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
BUILD = Path("target/spangrep")
COMPILER = os.environ["VALVALIA_COMPILER"]


def invoke(args, data=b"", codes=(0,)):
    run = subprocess.run(args, input=data, capture_output=True, timeout=45,
                         env=dict(os.environ, LC_ALL="C"))
    if run.returncode not in codes:
        raise AssertionError((args, run.returncode, run.stderr[:2500], run.stdout[-300:]))
    return run


def emit(source, name):
    digest = hashlib.sha256(Path(COMPILER).read_bytes())
    for path in sorted(source.glob("*.vva")):
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    ir = BUILD / f"{name}-{digest.hexdigest()}.vvair"
    if not ir.exists():
        invoke([COMPILER, "ir", source / "main.vva", "-o", ir])
    return ir


def execute(ir, engine, data, width=1):
    return invoke([COMPILER, "run", ir, "--engine", engine, "--grant", "input",
                   "--grant", "out", "--grant", f"threads={width}"], data).stdout


def grep(pattern, log):
    def records(flags):
        result = invoke(["grep", flags, "-e", pattern], log, (0, 1))
        if result.returncode == 1 and result.stdout:
            raise AssertionError("grep wrote data on no selection")
        return result.stdout.split(b"\n")[:-1]

    spans = []
    for row in records("-aEnbo"):
        number, start, data = row.split(b":", 2)
        spans.append((int(number), int(start), int(start) + len(data), data))
    selected = [int(row.split(b":", 1)[0]) for row in records("-aEn")]
    return spans, selected


def report(pattern, log):
    spans, selected = grep(pattern, log)
    rows = []
    for line in selected:
        rows.append(b"S:%d\n" % line)
        for number, start, end, data in spans:
            if number == line:
                rows.append(b"M:%d:%d:%d:%s\n" % (line, start, end, data))
    rows.append(b"C:%d\n" % len(selected))
    return b"".join(rows)


def compare(case, actual, expected):
    if actual != expected:
        i = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                 min(len(actual), len(expected)))
        part = slice(max(0, i - 50), i + 90)
        raise AssertionError((case, i, actual[part], expected[part]))


def fixtures(stage):
    log = (HERE / "demo.log").read_bytes()
    for p in (b"aa", b"[a-z][0-9]", b".:", b"[^ab]", b"[-a]", b"[]a]",
              rb"\.", rb"\[a\]", rb"\\", b"no such string", b""):
        yield p, log, report(p, log)
    for data in (b"", b"\n", b"a\na", b"a\n\n", b"\r\na\x00b"):
        yield b".", data, report(b".", data)
    for p, error in [(b"x[z-a]", b"range:3"), (b"ab[", b"bracket:2"),
                     (b"ab\\", b"escape:2"), (b"[a-b-c]", b"class:4"),
                     (b"a\t", b"printable:1"), (b"a" * 257, b"pattern:256")]:
        yield p, b"ignored\n", b"E:" + error + b"\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 2))
    args = parser.parse_args()
    BUILD.mkdir(exist_ok=True, parents=True)
    cases = list(fixtures(args.through))
    total, done = len(cases) + 1, 0
    try:
        print(invoke(["grep", "--version"]).stdout.splitlines()[0].decode())
        ir = emit(HERE, "main")
        data = b"cases\n"
        wanted = b""
        for p, log, answer in cases:
            data += b"%d\n%s\n%s" % (len(log), p, log)
            wanted += answer
        compare("cases", execute(ir, args.engine, data + b"\n"), wanted)
        done += len(cases)
        demo = (HERE / "demo.log").read_bytes()
        compare("find", execute(ir, args.engine, b"find\naa\n" + demo), report(b"aa", demo))
        done += 1
    finally:
        status = "complete" if done == total else "failed (see exception)"
        print(f"{args.engine} stage={args.through} expected={total} completed={done} "
              f"results={done} {status}")


if __name__ == "__main__":
    main()
