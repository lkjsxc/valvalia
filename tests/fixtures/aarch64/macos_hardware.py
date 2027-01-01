"""Prepare references on Linux, then link the objects and compare on Apple silicon."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile


def observation(case, result):
    status, output, error = result
    return dict(args=case.arguments, stdin=case.data.hex(), status=status,
                stdout=output.hex(), stderr=error.hex())


def inputs(compiler, work):
    # Only preparation needs the Linux fixtures. The Mac uses the standard library.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import macos
    from macos import programs, conformance

    ir = work / "input.vvair"
    native = work / "linux"
    empty = programs.Case()

    def freeze(source, *options):
        conformance.run([compiler, "ir", source, *options, "--no-store", "-o", ir])
        return [ir, *options, "--no-store"]

    def reference(flags, status):
        conformance.run([compiler, "build", *flags, "--target", "x86_64-linux", "-o", native])
        return conformance.run([native], status)

    flags = freeze("src/closed_semantics.vva")
    if reference(flags, 0) != (b"", b""):
        raise ValueError("closed checks produced unexpected output")
    yield "closed", flags, [observation(empty, (0, b"", b""))]

    workloads = list(programs.workloads())
    if not workloads:
        raise ValueError("empty example group")
    for name, grants, cases in workloads:
        script = name if "/" in name else name + "/main"
        flags = freeze(Path("examples") / (script + ".vva"))
        for grant in grants.split():
            flags.extend(["--grant", grant])
        interpreter = [compiler, "run", *flags, "--engine", "interpreter", "--"]
        yield name, flags, [observation(case, programs.observe(name, "interpreter", interpreter, case))
                            for case in cases]

    # Use the same observer as the model. Preserve source lines and check each
    # declared value or trap before accepting Linux diagnostic bytes as a reference.
    (work / conformance.SUPPORT.name).write_bytes(conformance.SUPPORT.read_bytes())
    source = work / "observed.vva"
    refused = 0
    for suite, cases in macos.fixtures():
        for path, (body, entry, grants, expected) in cases:
            source.write_text(body)
            flags = freeze(source, "--entry", entry) + grants
            if any(option.startswith("threads=") for option in grants):
                macos.image(compiler, work, flags, threads=True)
                refused += 1
                continue
            status = 1 if expected[0] == "trap" else 0
            out, err = reference(flags, status)
            conformance.validate(expected, out, err)
            yield suite + "/" + path.name, flags, [observation(empty, (status, out, err))]
    print(f"checked {refused} thread-grant refusals on Linux")


def prepare(compiler, folder):
    Path("target").mkdir(exist_ok=True)
    folder.mkdir()
    cases = []
    with tempfile.TemporaryDirectory(dir="target") as temp:
        work = Path(temp).resolve().relative_to(Path.cwd())
        for name, flags, runs in inputs(compiler, work):
            if not runs:
                raise ValueError(f"no inputs for {name}")
            obj = folder / f"{len(cases)}.o"
            subprocess.run([compiler, "build", *flags, "--target", "aarch64-macos", "-o", obj],
                           check=True, timeout=240)
            cases.append(dict(name=name, runs=runs))
    shutil.copyfile(__file__, folder / Path(__file__).name)
    (folder / "cases.json").write_text(json.dumps(cases) + "\n")
    files = sorted(folder.iterdir())
    with (folder / "SHA256SUMS").open("x") as manifest:
        for path in files:
            print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name, sep="  ", file=manifest)
    print(f"prepared {len(cases)} objects and {sum(len(c['runs']) for c in cases)} runs")


def replay(dead_strip, minimum):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        sys.exit("run the prepared bundle on macOS arm64")
    folder = Path(__file__).resolve().parent
    subprocess.run(["shasum", "-a", "256", "-c", "SHA256SUMS"], cwd=folder,
                   check=True, stdout=subprocess.DEVNULL)
    cases = json.loads((folder / "cases.json").read_bytes())
    objects = {f"{n}.o" for n in range(len(cases))}
    if not cases or any(not case["runs"] for case in cases):
        raise ValueError("empty comparison")
    if {p.name for p in folder.glob("*.o")} != objects:
        raise ValueError("object list differs from the comparison inputs")
    link = ["clang", "-arch", "arm64", f"-mmacosx-version-min={minimum}"]
    if dead_strip:
        link.append("-Wl,-dead_strip")
    count = 0
    with tempfile.TemporaryDirectory() as temp:
        for number, case in enumerate(cases):
            guest = Path(temp) / f"guest-{number}"
            subprocess.run([*link, folder / f"{number}.o", "-o", guest], check=True, timeout=90)
            for index, run in enumerate(case["runs"]):
                result = subprocess.run([guest, *run["args"]], input=bytes.fromhex(run["stdin"]),
                                        cwd=temp, env={}, capture_output=True, timeout=240)
                for field, actual in (("status", result.returncode), ("stdout", result.stdout.hex()),
                                      ("stderr", result.stderr.hex())):
                    if actual != run[field]:
                        raise ValueError(f"{case['name']} input {index} {field}: "
                                         f"expected {str(run[field])[:200]}, got {str(actual)[:200]}")
                count += 1
            guest.unlink()
    print(f"ok macOS arm64, {len(cases)} objects and {count} runs, "
          f"target={minimum}, dead_strip={dead_strip}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("compiler", type=Path)
    build.add_argument("folder", type=Path)
    run = commands.add_parser("run")
    run.add_argument("--dead-strip", action="store_true")
    run.add_argument("--deployment-target", default="11.0", metavar="VERSION",
                     help="minimum macOS version for the final link (default 11.0)")
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.compiler.resolve(), args.folder)
    else:
        replay(args.dead_strip, args.deployment_target)
