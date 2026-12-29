"""Run from the repository root with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
V = Path(os.environ["VALVALIA_COMPILER"])
COMMON = ["--no-store", "--library-dir", V.parent / "library"]
RUST = Path.home() / ".cargo/bin/rustc"


def cases(stage):
    yield (HERE / "fixtures/scripts").read_text(), (
        "map old 10 1\nmap new 12 0\nkey 1 0 x\nkey 2 0 a\nend 5\n")
    yield "show parse\nmap a 1\nend 0", "map a 1 0\nend 0\n"
    for text, error in [
        ("", "1 1 missing-end"), ("map a 0", "1 3 wait"),
        ("map a -1", "1 3 time"), ("map a 1000000001", "1 3 time"),
        ("map a 1\nkey 5 a\nkey 4 a", "3 2 order"),
        ("map a 1\nkey 2 x\nend 1", "3 2 order"),
        ("map a 1\nkey 4 x\nmap b 3", "3 1 command"),
        ("map a 1\nmap a 2", "2 2 map-name"),
        ("map a 1\nmap b 2\nmap c 3", "3 1 maps"),
        ("map a 1\nend 1\nkey 2 x", "3 1 after-end"),
        ("map a 1\nkey 2 ?", "2 3 name"),
        ("map a 1\nend 1 x", "2 3 fields"),
        ("map a 1\nkey 2", "2 3 fields"),
        ("map " + "a"*25 + " 1", "1 2 name"),
        ("map a 1\nbind cmd" + " k"*17, "2 19 width"),
        ("map a 1\n" + "x"*1025, "2 1 line"),
        ("map a 1\nkey 1000000000 z", "3 1 missing-end"),
    ]:
        yield text, f"error {error}\n"

    if stage >= 2:
        yield ("show pairs\nmap m 1\nbind big z z | g x z\nbind short z | g\n"
               "bind mid g x\nmap n 1\nbind same g\nend 2"), (
            "pair m 4 short g | 5 mid g x\npair m 4 short g | 3 big g x z\n"
            "pair m 5 mid g x | 3 big g x z\npair m 4 short z | 3 big z z\n")
        for aliases, why in [("x | x", "2 5 duplicate"), ("x |", "2 5 empty"),
                             ("| x", "2 3 empty"), ("g | | x", "2 5 empty"),
                             ("x y | z\nbind bar x y", "3 3 duplicate")]:
            yield f"map m 5\nbind foo {aliases}\nend 0", f"error {why}\n"

    if stage >= 3:
        yield ("show lookup\nmap a 1\nbind delta x | g x z\nbind go g\n"
               "bind top g g\nmap b 2\nbind other g\nend 0"), (
            "node a 0 - + []\nnode a 4 go + [g]\nnode a 5 top . [g g]\n"
            "node a 0 - + [g x]\nnode a 3 delta . [g x z]\nnode a 3 delta . [x]\n"
            "node b 0 - + []\nnode b 7 other . [g]\n")

    if stage >= 4:
        yield ("map old 5\nbind go g\nbind top g g\nbind swap t | y\n"
               "key 0 a\nkey 1 g\nkey 2 g\nkey 2 y\nend 4"), (
            "old literal a 1 1 0 unbound\nold action top 2 3 2 exact\n"
            "old action swap 4 4 2 exact\n")
        yield "map empty 4\nend 1", ""

    if stage >= 5:
        yield ("map m 10\nbind one a\nbind long a b c\nbind pair b d\n"
               "key 0 a\nkey 2 b\nkey 6 d\nend 7"), (
            "m action one 1 1 6 mismatch\nm action pair 2 3 6 exact\n")
        yield ("map m 10\nbind long a b c\nbind bit b\n"
               "key 0 a\nkey 1 b\nkey 2 d\nend 3"), (
            "m literal a 1 1 2 mismatch\nm action bit 2 2 2 exact\nm literal d 3 3 2 unbound\n")
        yield ("map m 10\nbind one a\nbind two a b\nbind long a b c d\n"
               "key 1 a\nkey 2 b\nkey 3 c\nkey 4 x\nend 9"), (
            "m action two 1 2 4 mismatch\nm literal c 3 3 4 unbound\nm literal x 4 4 4 unbound\n")


def run(cmd, timeout=45):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, timeout=timeout, check=True)
    return result.stdout.decode()


def compare(label, data, expected, got):
    if got == expected:
        return
    parts = got.split(".\n")
    for i, (script, answer) in enumerate(data):
        if i >= len(parts) or parts[i] != answer:
            raise AssertionError((label, i, script, answer, parts[i:i+1]))
    raise AssertionError((label, "extra output", got[-100:]))


def check(engine, stage, root):
    data = list(cases(stage))
    scripts = root / "scripts"
    scripts.write_text("\n.\n".join(text.rstrip("\n") for text, _ in data))
    expected = "".join(out + ".\n" for _, out in data)
    rust = root / "witness"
    run([RUST, "--edition=2024", HERE / "witness.rs", "-o", rust])
    compare("Rust", data, expected, run([rust, scripts]))
    cmd = [V, "run", HERE / "main.vva", *COMMON, "--engine", engine,
           "--grant", f"source={root}", "--grant", "out"]
    compare(engine, data, expected, run(cmd))
    print(f"PASS through {stage} {engine} + Rust, {len(data)} scripts, {len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 6), required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as work:
        check(args.engine, args.through, Path(work).resolve())
