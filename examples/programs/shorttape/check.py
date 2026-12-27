"""Check one engine against every exact segmentation of each complete tape."""

import argparse
import itertools
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent


def parses(tape):
    if not tape:
        yield ()
    for command in (b"a", b"ab", b"bc"):
        if tape.startswith(command):
            for rest in parses(tape[len(command):]):
                yield (command,) + rest


def oracle(line):
    chunks = line.split(b"|")
    tape = b"".join(chunks)
    if len(tape) > 24 or (line and b"" in chunks):
        return b"error"
    solutions = list(parses(tape))
    if not solutions:
        return b"error"
    commands, = solutions  # A second solution is a grammar failure.
    position = 0
    for command in commands:
        if command == b"bc":
            position = 0
        else:
            position += {b"a": 1, b"ab": 10}[command]
    return b"[" + b",".join(commands) + b"] " + str(position).encode()


def cases():
    demo = (HERE / "demo.in").read_bytes().splitlines()
    if b"".join(oracle(line) + b"\n" for line in demo) != (HERE / "demo.out").read_bytes():
        raise SystemExit("demo.out disagrees with the oracle")
    yield from demo
    for cuts in itertools.product((b"", b"|"), repeat=5):
        yield b"a" + b"".join(cut + bytes([byte]) for cut, byte in zip(cuts, b"bcaab"))
    for size in range(4):
        for letters in itertools.product(b"abc", repeat=size):
            yield bytes(letters)
    yield from (b"a\xff", b"|", b"|a", b"a|", b"a||a", b"ab|bc", b"aba|b|c",
                b"a" * 24, b"ab" * 12, b"|".join([b"a"] * 24),
                b"a" * 25, b"ab" * 12 + b"|a", b"b", b"ab")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    lines = list(cases())
    expected = [oracle(line) + b"\n" for line in lines]
    compiler = os.environ.get("VALVALIA_COMPILER", "valvalia")
    result = subprocess.run(
        [compiler, "run", HERE / "main.vva", "--engine", engine,
         "--grant", "input", "--grant", "out"],
        input=b"\n".join(lines), stdout=subprocess.PIPE, check=True,
    )
    actual = result.stdout.splitlines(keepends=True)
    errors = 0
    for line, want, got in itertools.zip_longest(lines, expected, actual):
        if want != got:
            print(f"{line!r} expected {want!r}, got {got!r}")
            errors += 1
    summary = f"{engine} returned {len(actual)}/{len(lines)} rows"
    if errors:
        raise SystemExit(f"{summary}, failed with {errors} differences")
    print(f"{summary}, complete")


if __name__ == "__main__":
    main()
