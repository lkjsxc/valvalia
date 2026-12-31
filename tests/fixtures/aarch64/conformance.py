"""Compare runnable scalar, task and trap cases on a single checked IR per input."""
from pathlib import Path
import re
import subprocess
import sys

SUITES = "regalloc wide_scalars scalar_order f32 bulk float_text trap task".split()
ROOT = Path("tests/conformance")
SUPPORT = ROOT / "regalloc/failing.vva"


def declared(key, source):
    line = re.search("^// " + key + r": (.*)$", source, re.M)
    return line[1] if line else ""


def fixture(path):
    text = path.read_text()
    expected = declared("expect", text).split()
    if path == SUPPORT or expected[:1] == ["reject"]:
        return None
    if not expected or expected[0] not in ("trap", "value", "output"):
        raise ValueError(f"{path}: unrecognized expectation {expected}")
    if expected[0] == "output":
        return text, "main", [], expected

    # An executable can only enter a unit function. Append an observer
    # after the fixture so traps retain their original source lines.
    function = declared("entry", text) or ("main" if "fn main(" in text else "probe")
    threaded = f"fn {function}(threads: Threads)" in text
    call = function + ("(threads)" if threaded else "()")
    if expected[0] == "value":
        literal = expected[1]
        if literal.startswith(("f32:", "f64:")):
            call += ".to_bits()"
            literal = literal.split(":")[1]
        if literal == str(-(1 << 127)):
            literal = "i128::MIN"
        if literal == str((1 << 128) - 1):
            literal = "u128::MAX"
        statement = f"assert!({call} == {literal});"
    else:
        statement = f"let _ = {call};"
    parameters = "threads: Threads, _err: Stderr" if threaded else "_world: World"
    grants = ["--grant", "_err", "--grant", "threads=2"] if threaded else []
    return text + f"\npub fn observed({parameters}) {{ {statement} }}\n", "observed", grants, expected


def run(argv, status=0):
    result = subprocess.run(argv, input=b"", capture_output=True, timeout=90)
    if result.returncode != status:
        raise RuntimeError(f"{argv} exited {result.returncode}: {result.stderr[:460]!r}")
    return result.stdout, result.stderr


def validate(expected, out, err):
    if expected[0] != "trap":
        output = bytes.fromhex("".join(expected[1:])) if expected[0] == "output" else b""
        if err or out != output:
            raise AssertionError((expected, out[:70], err[:110]))
        return
    site = re.search(rb"[.]vva:(\d+):(?:\d+:)?\s*(R\d+)\b", err)
    if not site:
        raise AssertionError((expected, err[:220]))
    # Match src/test_runner.vva's treatment of indexed panic messages.
    code = "R0004" if int(site[2][1:]) >= 16 else site[2].decode()
    if code != expected[1] or len(expected) > 2 and site[1].decode() != expected[2]:
        raise AssertionError((expected, err[:220]))


def check(compiler, qemu, work, generated):
    source, entry, grants, expected = generated
    unit, ir, binary = (work / ("observed" + suffix) for suffix in (".vva", ".vvair", ".elf"))
    unit.write_text(source)
    run([compiler, "ir", unit, "--entry", entry, "--no-store", "-o", ir])
    status = 1 if expected[0] == "trap" else 0
    inputs = [ir, "--entry", entry, *grants, "--no-store"]
    result = run([compiler, "run", *inputs, "--engine", "interpreter"], status)
    validate(expected, *result)
    native = []
    for arch in ("x86_64", "aarch64"):
        run([compiler, "build", *inputs, "--target", arch + "-linux", "-o", binary])
        result = run([qemu, binary] if arch == "aarch64" else [binary], status)
        validate(expected, *result)
        native.append(result)
    if native[0] != native[1]:
        raise AssertionError(repr(native)[:360])


def main(compiler, qemu, folder):
    work = Path(folder)
    (work / SUPPORT.name).write_bytes(SUPPORT.read_bytes())
    total = 0
    for suite in SUITES:
        cases = 0
        for path in sorted((ROOT / suite).glob("*.vva")):
            generated = fixture(path)
            if generated is not None:
                try:
                    check(compiler, qemu, work, generated)
                except Exception as error:
                    raise RuntimeError(f"failed {path}") from error
                cases += 1
        if not cases:
            raise ValueError(f"{suite}: no executable cases found")
        total += cases
        print(f"ok {suite} {cases} cases", flush=True)
    print(f"ok {total} cases on interpreter, x86-64 and AArch64")


if __name__ == "__main__":
    main(*sys.argv[1:])
