"""Compare Drv Forge with a fresh, networkless Nix store per invocation."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import uuid

HERE = Path(__file__).resolve().parent
IMAGE = "nixos/nix:2.24.11"
TEXTS = ["", "abc", "hello\n", "a\tb\rc", 'a"b\\c', "λ", "x"*55,
         "x"*56, "x"*64, "x"*1000]


def nix(script, *args, timeout=40):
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


def program(engine, *args, entry="texts", grants=(), timeout=50):
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva",
           "--engine", engine, "--entry", entry, "--grant", "args", "--grant", "out"]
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


def oracle(expr):
    rows = nix("""
        paths=$(nix-instantiate -E "$1")
        for drv in $paths; do
            echo "$drv"
            nix-store --query --outputs "$drv"
            cat "$drv"
            echo
        done
    """, expr).splitlines()
    return [(p.decode(), output.decode(), b)
            for p, output, b in zip(rows[::3], rows[1::3], rows[2::3], strict=True)]


def compare(engine):
    rows = oracle((HERE / "fixtures.nix").read_text())
    equal(len(rows), 5)
    outputs = [fields for _, fields, _ in rows]
    bodies = program(engine, *outputs, entry="main").splitlines()
    equal(bodies, [body for _, _, body in rows])
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 3), required=True)
    options = parser.parse_args()
    done = count = 0
    try:
        count += texts(options.engine)
        done = 1
        if options.through >= 2:
            count += compare(options.engine)
            done = 2
    finally:
        state = "complete" if done == options.through else "failed (see exception)"
        print(f"{options.engine} stages {done}/{options.through}, {count} results, {state}")


if __name__ == "__main__":
    main()
