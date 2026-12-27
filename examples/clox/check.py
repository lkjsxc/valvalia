"""Compare with the clox test annotations and two builds of the original C."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parent
PIN = "75b3088c54c39ea43dfd250dfbf5c22277ef08430621811d876150912fad58f1"
TWIN = "closure/assign_to_closure.lox"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def corpus(root):
    tests = sorted((root / "test").rglob("*.lox"))
    files = tests + sorted((root / "c").glob("*.[ch]"))
    digest = sha256()
    for path in files:
        digest.update(str(path.relative_to(root)).encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    require(digest.hexdigest() == PIN, "expected craftinginterpreters 71981404 c and test")
    cases = {}
    for path in tests:
        name = path.relative_to(root / "test")
        if name.parts[0] in ("benchmark", "expressions", "scanning"):
            continue
        data = path.read_bytes()
        if b"// nontest" not in data:
            cases[str(name)] = data
    require(len(tests) == 265 and len(cases) == 246, "clox test selection changed")
    return cases


# Follow tool/bin/test.dart, including C-specific line overrides.
def annotations(name, data, result):
    status, out, err = result
    lines = []
    errors = set()
    runtime = None
    for n, line in enumerate(data.splitlines(), 1):
        if m := re.search(rb"// expect: ?(.*)", line):
            lines.append(m[1] + b"\n")
        elif m := re.search(rb"// (Error.*)", line):
            errors.add((n, m[1]))
        elif m := re.search(rb"// \[(?:c )?line (\d+)\] (Error.*)", line):
            errors.add((int(m[1]), m[2]))
        elif m := re.search(rb"// expect runtime error: (.+)", line):
            runtime = (n, m[1])
    require(out == b"".join(lines), (name, "stdout", out, lines))
    require(status == (70 if runtime else 65 if errors else 0), (name, status, err))
    if runtime:
        n, message = runtime
        require(err.startswith(message + f"\n[line {n}] in ".encode()), (name, err, runtime))
    else:
        found = set()
        for line in err.splitlines():
            m = re.fullmatch(rb"\[line (\d+)\] (Error.*)", line)
            require(m, (name, line))
            found.add((int(m[1]), m[2]))
        require(found == errors, (name, found, errors))
    return len(lines) + len(errors) + int(runtime is not None)


def observe(command, data=b""):
    p = subprocess.run(command, input=data, capture_output=True, timeout=1800)
    return p.returncode, p.stdout, p.stderr


def reference(root, cases, tmp):
    src = tmp / "c"
    src.mkdir()
    for path in (root / "c").glob("*.[ch]"):
        shutil.copyfile(path, src / path.name)
    expected = {}
    count = 0
    for stress in (False, True):
        if stress:
            config = src / "common.h"
            config.write_text(config.read_text().replace("#undef DEBUG_STRESS_GC", ""))
        exe = tmp / "clox"
        subprocess.run(["cc", "-std=c99", "-O2", *sorted(src.glob("*.c")), "-o", exe],
                       check=True)
        for name, data in cases.items():
            result = observe([exe, root / "test" / name])
            n = annotations(name, data, result)
            if stress:
                require(expected[name] == result, (name, "C stress mismatch"))
            else:
                expected[name] = result
                count += n
    print("C normal and stressed", len(expected), "tests,", count, "expectations, exits",
          dict(Counter(x[0] for x in expected.values())), flush=True)
    return expected


def commands(compiler, directory, tmp):
    ir = tmp / "program.vvair"
    exe = tmp / "program"
    grants = [arg for name in ("args", "input", "out", "errors", "status", "clock")
              for arg in ("--grant", name)]
    subprocess.run([compiler, "ir", directory, "-o", ir], check=True)
    subprocess.run([compiler, "build", ir, *grants, "-o", exe], check=True)
    print(directory.name, "IR", sha256(ir.read_bytes()).hexdigest(),
          "ELF", sha256(exe.read_bytes()).hexdigest(), flush=True)
    return {"native": [exe], "interpreter": [compiler, "run", ir, "--engine", "interpreter",
                                            *grants, "--"]}


def batch(command, cases, expected):
    data = b"".join(source + b"\0" for source in cases.values())
    status, records, err = observe(command, data)
    require(status == 0 and not err, ("batch", status, err))
    for name in cases:
        require(records, ("missing", name))
        code = records[0]
        out, err, records = records[1:].split(b"\0", 2)
        require((code, out, err) == expected[name], (name, code, out, err, expected[name]))
    require(not records, "extra records")


def compare(compiler, tmp, cases, expected):
    subprocess.run([compiler, "test", SOURCE], check=True)
    for engine, command in commands(compiler, SOURCE, tmp).items():
        for flags in ([], ["--stress-gc"]):
            if engine == "interpreter":
                # Amortize IR checking. Also exercise real process exits for each status.
                # Run the long jump-limit case separately to expose progress.
                large = "limit/loop_too_large.lox"
                small = {name: data for name, data in cases.items() if name != large}
                batch_command = [*command, "--batch", *flags]
                batch(batch_command, small, expected)
                print(engine, flags, len(small), "matches, checking", large, flush=True)
                batch(batch_command, {large: cases[large]}, expected)
                singles = (TWIN, "limit/too_many_constants.lox", "limit/stack_overflow.lox")
            else:
                singles = cases
            for name in singles:
                actual = observe([*command, *flags], cases[name])
                require(actual == expected[name], (engine, flags, name, actual, expected[name]))
            print(engine, flags, len(cases), "matches,", len(singles), "process exits", flush=True)


def wrong_twin(compiler, tmp, cases, expected):
    directory = tmp / "private"
    directory.mkdir()
    for path in SOURCE.glob("*.vva"):
        shutil.copyfile(path, directory / path.name)
    heap = directory / "heap.vva"
    line = "if cell.matches(frame, slot) { return *key; }"
    source = heap.read_text()
    require(source.count(line) == 1, "capture lookup changed")
    heap.write_text(source.replace(line, ""))
    for engine, command in commands(compiler, directory, tmp).items():
        for flags in ([], ["--stress-gc"]):
            wrong = observe([*command, *flags], cases[TWIN])
            require(wrong == (0, b"local\nafter f\nlocal\nafter g\n", b"") and
                    expected[TWIN] == (0, b"local\nafter f\nafter f\nafter g\n", b""),
                    (engine, flags, "wrong twin did not change line 3 as expected", wrong))
            try:
                annotations(TWIN, cases[TWIN], wrong)
            except ValueError:
                print(engine, flags, "rejected private capture on line 3", flush=True)
            else:
                raise ValueError("private capture escaped")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("compiler", type=Path)
    parser.add_argument("upstream", type=Path)
    args = parser.parse_args()
    compiler = args.compiler.resolve()
    print("compiler", sha256(compiler.read_bytes()).hexdigest(), flush=True)
    cases = corpus(args.upstream)
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        expected = reference(args.upstream, cases, tmp)
        compare(compiler, tmp, cases, expected)
        wrong_twin(compiler, tmp, cases, expected)
    print("complete, 984/984 comparisons and 4/4 private captures rejected")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"failed before all 984 comparisons and 4 controls completed: {error}")
