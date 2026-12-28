"""Compare Drv Forge with a fresh, networkless Nix store per invocation."""
import argparse
import mistakes
import speed
import json
import os
from pathlib import Path
import subprocess
import uuid
import tempfile

HERE = Path(__file__).resolve().parent
IMAGE = "nixos/nix:2.24.11"
TEXTS = ["", "abc", "hello\n", "a\tb\rc", 'a"b\\c', "λ", "x"*55,
         "x"*56, "x"*64, "x"*1000]


def nix(script, *args, timeout=120):
    name = "drvforge-" + uuid.uuid4().hex
    command = ["docker", "run", "--rm", "--name", name, "--network=none",
               "--cap-drop=ALL", "--security-opt=no-new-privileges", "--cpus=1",
               "-e", "NIX_CONFIG=build-users-group =\nsandbox = false\nsubstituters =\nmax-jobs = 1",
               "--entrypoint", "/bin/sh", IMAGE, "-eu", "-c", script, "check", *args]
    try:
        return subprocess.check_output(command, timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run(["docker", "rm", "-f", name], timeout=10)
        raise


def program(engine, *args, entry="texts", grants=("out",), timeout=50):
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva",
           "--engine", engine, "--entry", entry, "--grant", "args"]
    for grant in grants:
        cmd.extend(["--grant", grant])
    return subprocess.check_output([*cmd, "--", *args], timeout=timeout)


def equal(actual, expected):
    if actual != expected:
        raise AssertionError(f"got {actual!r}, expected {expected!r}")


def texts(engine):
    pairs = [(f"text-{i}", value) for i, value in enumerate(TEXTS)]
    expr = "[ " + " ".join(f'(builtins.toFile "{name}" {json.dumps(value, ensure_ascii=False)})'
                            for name, value in pairs) + " ]"
    expected = json.loads(nix('nix-instantiate --eval --strict --json -E "$1"', expr))
    actual = program(engine, *(s for pair in pairs for s in pair)).decode().splitlines()
    equal(actual, expected)
    return len(pairs)


def oracle(expr, inspect=False):
    data = nix(r"""
        paths=$(nix-instantiate -E "$1")
        for drv in $paths; do
            echo "$drv"
            cat "$drv"
            echo
        done
        printf '\000'
        if test "$2" = yes; then
            nix --extra-experimental-features nix-command derivation show $paths
        fi
    """, expr, "yes" if inspect else "no")
    raw, details = data.split(b"\0")
    rows = raw.splitlines()
    files = {p.decode(): b for p, b in zip(rows[::2], rows[1::2], strict=True)}
    return files, json.loads(details) if inspect else {}


def compare(engine, through):
    root = HERE.parents[2] / "target"
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as folder:
        program(engine, str(through), entry="main", grants=[f"files={folder}"])
        if through >= 5:
            control = Path(folder) / "control.txt"
            right, wrong = control.read_bytes().splitlines()
            control.unlink()
        actual = {"/nix/store/" + p.name: p.read_bytes() for p in Path(folder).iterdir()}
    expected, _ = oracle(f'({(HERE / "fixtures.nix").read_text()}) {through}')
    equal(len(expected), 5 + (through >= 3) + 3 * (through >= 5) + 3 * (through >= 6))
    descriptions = {}
    if through >= 8:
        packages, descriptions = oracle((HERE / "palette.nix").read_text(), through >= 9)
        if through >= 9:
            equal(sorted(descriptions), sorted(packages))
        equal(len(packages), 10)
        expected.update(packages)
    equal(sorted(actual), sorted(expected))
    for path, body in expected.items():
        equal(actual[path], body)
    count = len(expected)
    jobs = {}
    if through >= 4:
        jobs["hello"] = b"hello\n"
    if through >= 5:
        leaf = next(b for p, b in expected.items() if p.endswith("-leaf.drv"))
        equal(right, leaf.split(b'"')[3])
        if right == wrong:
            raise AssertionError("paths-only control survived")
        print(f"leaf Nix = modulo = {right.decode()}, paths-only = {wrong.decode()}")
        jobs["leaf"] = b"red green blue\n"
        count += 1
    if through >= 6:
        jobs["check-pin"] = b"violet ok\n"
    if through >= 8:
        jobs.update({
            "bootstrap": b'#!/bin/sh\nexec /bin/sh "$@"\n',
            "red": b"ruby\n",
            "blue": b"azure\n",
            "yellow": b"lemon\n",
            "purple": b"ruby+azure\n",
            "green": b"azure+lemon\n",
            "orange": b"lemon+ruby\n",
            "warm": b"lemon+ruby+ruby\n",
            "cool": b"ruby+azure+azure+lemon\n",
            "swatch": b"lemon+ruby+ruby+ruby+azure+azure+lemon\n",
        })
    if jobs:
        realise(actual, jobs, descriptions)
        count += len(descriptions)
    return count + len(jobs)


def realise(actual, jobs, descriptions):
    # A new container has never seen the oracle expression or its outputs.
    # Supply only generated files. Register their references in one batch.
    targets = [next(p for p in actual if p.endswith(f"-{key}.drv")) for key in jobs]
    files = []
    for path, body in actual.items():
        refs = [p for p in actual if p.encode() in body]
        record = "\n".join([path, "", str(len(refs)), *refs, ""])
        files.extend([path, body.decode(), record])
    data = nix(r"""
        inspect=$1
        shift
        echo violet > /tmp/forge.txt
        while test "$1" != --; do
            test ! -e "$1"
            printf %s "$2" > "$1"
            printf %s "$3" >> /tmp/records
            shift 3
        done
        shift
        nix-store --register-validity < /tmp/records
        for drv do
            result=$(nix-store --realise "$drv")
            cat "$result"
            printf '\000'
        done
        if test "$inspect" = yes; then
            nix --extra-experimental-features nix-command derivation show "$@"
        fi
    """, "yes" if descriptions else "no", *files, "--", *targets)
    *contents, details = data.split(b"\0")
    equal(contents, list(jobs.values()))
    if descriptions:
        registered = json.loads(details)
        for path, description in descriptions.items():
            equal(registered[path], description)
        print(f"{len(descriptions)} package paths, raw ATerms and Nix descriptions, 0 differences")
    for path, content in zip(targets, jobs.values()):
        print(f"realised {path} = {content!r}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 11), required=True)
    options = parser.parse_args()
    done = count = 0
    try:
        count += texts(options.engine)
        done = 1
        if options.through >= 2:
            count += compare(options.engine, options.through)
            done = min(options.through, 6)
        if options.through >= 7:
            count += mistakes.check(nix)
            done = min(options.through, 9)
        if options.through >= 10:
            count += speed.run(options.engine, program, nix)
            done = 10
    finally:
        state = "complete" if done == options.through else "failed (see exception)"
        print(f"{options.engine} stages {done}/{options.through}, {count} results, {state}")


if __name__ == "__main__":
    main()
