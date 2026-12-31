"""Run the supported Linux fixture inputs through the Mach-O ABI model."""
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conformance
import programs


def image(compiler, work, flags, *, threads=False, clock=False):
    obj = work / "observed.o"
    obj.unlink(missing_ok=True)
    build = [compiler, "build", *flags, "--target", "aarch64-macos", "-o", obj]
    if threads:
        # A thread grant must fail before output, even for a serial fallback.
        out, err = conformance.run(build, 1)
        if out or obj.exists() or not err.endswith(b"E_TARGET entry capability unavailable on aarch64-macos\n"):
            raise AssertionError((out[:100], err[:480]))
        return None
    conformance.run(build)
    subprocess.run(["bash", "tools/macos-model.sh", work, obj.name, "--clock" if clock else ""],
                   check=True, timeout=90)
    return work / "model"


def fixture(compiler, qemu, work, example):
    source, ir, native = (work / ("observed" + suffix) for suffix in (".vva", ".vvair", ".elf"))
    body, entry, grants, expected = example
    source.write_text(body)
    conformance.run([compiler, "ir", source, "--entry", entry, "--no-store", "-o", ir])
    flags = [ir, "--entry", entry, *grants, "--no-store"]
    model = image(compiler, work, flags, threads=any(g.startswith("threads=") for g in grants))
    if model is None:
        return False
    status = 1 if expected[0] == "trap" else 0
    observed = conformance.run([qemu, model], status)
    conformance.validate(expected, *observed)
    conformance.run([compiler, "build", *flags, "--target", "x86_64-linux", "-o", native])
    reference = conformance.run([native], status)
    if reference != observed:
        raise AssertionError((reference, observed))
    return True


def fixtures():
    for suite in conformance.SUITES:
        cases = []
        for path in sorted((conformance.ROOT / suite).glob("*.vva")):
            example = conformance.fixture(path)
            if example is not None:
                cases.append((path, example))
        if not cases:
            raise ValueError(f"{suite}: no cases found")
        yield suite, cases


def compare(compiler, qemu, work, name, grants, cases):
    script = name if "/" in name else name + "/main"
    source = Path("examples") / f"{script}.vva"
    ir = work / "program.vvair"
    conformance.run([compiler, "ir", source, "--no-store", "-o", ir])
    flags = [ir, "--no-store"]
    for grant in grants.split():
        flags.extend(["--grant", grant])
    model = image(compiler, work, flags, clock="clock" in grants.split())
    interpreter = [compiler, "run", *flags, "--engine", "interpreter", "--"]
    for case in cases:
        observed = programs.observe(name, "macOS model", [qemu, model], case)
        if programs.observe(name, "interpreter", interpreter, case) != observed:
            raise AssertionError((name, case.arguments, "different bytes or status"))
    print(f"ok {name} {len(cases)} inputs", flush=True)


def main(compiler, emulator, folder):
    (folder / conformance.SUPPORT.name).write_bytes(conformance.SUPPORT.read_bytes())
    workloads = list(programs.workloads())
    suites = list(fixtures())
    if not workloads or not suites or any(not cases for _, _, cases in workloads):
        raise ValueError("empty macOS test group")
    inputs = sum(len(cases) for _, _, cases in workloads)
    planned = inputs + sum(len(cases) for _, cases in suites)
    done = refused = 0
    try:
        for name, grants, cases in workloads:
            compare(compiler, emulator, folder, name, grants, cases)
            done += len(cases)
        for suite, cases in suites:
            for name, example in cases:
                if not fixture(compiler, emulator, folder, example):
                    refused += 1
                done += 1
            print(f"ok {suite} {len(cases)} cases", flush=True)
    except Exception as error:
        raise RuntimeError(f"macOS model failed at {name} after {done}/{planned} checks") from error
    print(f"complete macOS model {done}/{planned} checks ({inputs} program inputs, "
          f"{done - inputs - refused} fixtures, {refused} thread-grant refusals)")


if __name__ == "__main__":
    main(*(Path(arg).resolve() for arg in sys.argv[1:]))
