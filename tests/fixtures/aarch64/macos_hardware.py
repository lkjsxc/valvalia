"""Prepare references on Linux, then link the objects and compare on Apple silicon."""
import argparse
from collections import Counter
import errno
import hashlib
import json
import os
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


def checksum(path):
    return f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"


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
    for script in (Path(__file__), Path(__file__).with_name("macos_link.py")):
        shutil.copyfile(script, folder / script.name)
    (folder / "cases.json").write_text(json.dumps(cases) + "\n")
    files = sorted(folder.iterdir())
    with (folder / "SHA256SUMS").open("x") as manifest:
        for path in files:
            print(checksum(path), file=manifest)
    print(f"prepared {len(cases)} objects and {sum(len(c['runs']) for c in cases)} runs")


def verify(folder, *metadata):
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        sys.exit("run the prepared bundle on macOS arm64")
    # A truncated manifest can still pass shasum -c. Account for every input.
    files = [folder / name for name in metadata] + list(folder.glob("*.o"))
    recorded = (folder / "SHA256SUMS").read_text().splitlines()
    if sorted(recorded) != sorted(checksum(path) for path in files):
        raise ValueError("SHA256SUMS does not match the complete bundle")


def replay(dead_strip, minimum, check_link):
    folder = Path(__file__).resolve().parent
    verify(folder, "cases.json", Path(__file__).name, "macos_link.py")
    if check_link:
        sys.path.insert(0, str(folder))
        import macos_link
        totals = Counter()
    cases = json.loads((folder / "cases.json").read_bytes())
    objects = {f"{n}.o" for n in range(len(cases))}
    if not cases or any(not case["runs"] for case in cases):
        raise ValueError("empty comparison")
    if {p.name for p in folder.glob("*.o")} != objects:
        raise ValueError("object list differs from the comparison inputs")
    link = ["clang", "-arch", "arm64", f"-mmacosx-version-min={minimum}"]
    if dead_strip:
        link.append("-Wl,-dead_strip")
    total = sum(len(case["runs"]) for case in cases)
    count = 0
    with tempfile.TemporaryDirectory() as temp:
        for number, case in enumerate(cases):
            guest = Path(temp) / f"guest-{number}"
            obj = folder / f"{number}.o"
            subprocess.run([*link, obj, "-o", guest], check=True, timeout=90)
            if check_link:
                try:
                    totals.update(macos_link.check(obj, guest))
                except Exception as error:
                    message = f"link check failed for {case['name']} after {count}/{total} runs"
                    raise RuntimeError(message) from error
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
    if check_link:
        print(f"checked {totals['addresses']} addresses, {totals['calls']} imported calls, "
              f"{totals['pointers']} constant pointers")
    print(f"complete macOS arm64, {len(cases)} objects and {count}/{total} runs, "
          f"target={minimum}, dead_strip={dead_strip}")


def refused_writes(hello):
    def refuse(fd, name):
        # subprocess restores SIGPIPE before exec. The guest must handle it.
        result = subprocess.run([hello], input=b"", stdout=fd, stderr=subprocess.PIPE,
                                env={}, timeout=15)
        expected = f"examples/hello.vva:3: R0007 Stdout 1 write: {name} ({getattr(errno, name)})\n"
        if result.returncode != 1 or result.stderr != expected.encode():
            raise ValueError((name, result.returncode, result.stderr[:256]))

    read, write = os.pipe()
    with os.fdopen(read, "rb") as reader:
        with os.fdopen(write, "wb") as writer:
            refuse(reader, "EBADF")
            os.set_blocking(write, False)
            filled = 0
            for size in (4096, 1):
                while True:
                    try:
                        filled += os.write(write, b"." * size)
                    except BlockingIOError:
                        break
            refuse(writer, "EAGAIN")
        if not filled or reader.read() != b"." * filled:
            raise ValueError("unexpected bytes in the full pipe")
    read, write = os.pipe()
    os.close(read)
    with os.fdopen(write, "wb") as writer:
        refuse(writer, "EPIPE")


def streams(folder):
    verify(folder, "macos-smoke.sh")
    with tempfile.TemporaryDirectory() as temp:
        hello, command = Path(temp) / "hello", Path(temp) / "command"
        for guest in hello, command:
            subprocess.run(["clang", "-arch", "arm64", "-mmacosx-version-min=11.0",
                            folder / (guest.name + ".o"), "-o", guest], check=True, timeout=90)
        refused_writes(hello)
        for args, value, data in (
            ([], None, b""),
            ([b"", b"=", b"\xff", b"a\nb", b""], b"", bytes(range(256)) * 17),
            ([b"ab" * 2049, b"c", b"\xffabc"], b"\xff=raw", bytes(range(256)) * 4097),
            ([b"%03d" % i for i in range(512)], b"\n\t\x01", b"\xff\x00"),
        ):
            env = {b"VALVALIA_SAMPL": b"short", b"VALVALIA_SAMPLE_MORE": b"long"}
            if value is not None:
                env[b"VALVALIA_SAMPLE"] = value
            expected = b"".join(b"arg:" + arg + b"\n" for arg in args)
            expected += b"absent\n" if value is None else b"value:" + value + b"\n"
            result = subprocess.run([command, *args], input=data, capture_output=True,
                                    cwd=temp, env=env, timeout=30)
            if (result.returncode, result.stdout, result.stderr) != (7, expected + data + b"cleanup\n", b""):
                raise ValueError((len(args), len(data), result.returncode, result.stderr[:256]))
    print("ok macOS arm64, EBADF, EAGAIN, EPIPE and four binary command inputs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("compiler", type=Path)
    build.add_argument("folder", type=Path)
    commands.add_parser("streams", help="test the six-object smoke bundle").add_argument(
        "folder", type=Path)
    run = commands.add_parser("run")
    run.add_argument("--dead-strip", action="store_true")
    run.add_argument("--check-link", action="store_true",
                     help="compare linked addresses, import stubs and fixups with the object")
    run.add_argument("--deployment-target", default="11.0", metavar="VERSION",
                     help="minimum macOS version for the final link (default 11.0)")
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.compiler.resolve(), args.folder)
    elif args.mode == "streams":
        streams(args.folder.resolve())
    else:
        replay(args.dead_strip, args.deployment_target, args.check_link)
