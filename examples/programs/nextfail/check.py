"""Compare one engine with a FIFO of fresh session numbers."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ.get("VALVALIA_COMPILER", "target/valvalia")


def expected(text):
    # Number every open forever. Cancel on close, even before the next selection.
    names = []
    live = {}
    pending = []
    answers = []
    for line in text.splitlines():
        if line == "next":
            answers.append(names[pending.pop(0)] if pending else "-")
            continue
        event, name = line.split()
        if event == "open":
            assert name not in live
            live[name] = len(names)
            names.append(name)
        elif event == "close":
            serial = live.pop(name)
            if serial in pending:
                pending.remove(serial)
        else:
            assert event == "fail"
            serial = live[name]
            if serial not in pending:
                pending.append(serial)
    return "".join(name + "\n" for name in answers)


def cases():
    for fixture in ("reopen", "order", "demo"):
        yield fixture, (HERE / f"{fixture}.txt").read_text()
    yield "ack", "next\nopen x\nopen X\nfail x\nfail X\nfail x\nnext\nfail x\nnext\nnext\nnext"
    yield "stale", "open a\nfail a\nclose a\n" * 42 + "next\nnext\n"
    names = ["SessionNameLong" + c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnop"]
    yield "wide", "\r\n".join(
        [f"open {n}" for n in names] + [f"fail {n}" for n in reversed(names)] + ["next"] * 44
    ) + "\r\n"
    yield "empty", ""


def check_arena(engine):
    source = HERE / "arena.vva"
    subprocess.run([COMPILER, "run", source, "--engine", engine], check=True)
    # Change just the receiving arena of the legal lookup.
    text = source.read_text()
    use = "other.get(&foreign)"
    if text.count(use) != 1:
        raise SystemExit("expected one foreign-handle control site")
    line = text[:text.index(use)].count("\n") + 1
    with tempfile.TemporaryDirectory() as tmp:
        foreign = Path(tmp) / "foreign.vva"
        foreign.write_text(text.replace(use, "sessions.get(&foreign)"))
        result = subprocess.run([COMPILER, "check", foreign], capture_output=True, text=True)
        diagnostic = result.stdout + result.stderr
        if result.returncode <= 0 or f"foreign.vva:{line}:17: E_BRAND " not in diagnostic:
            raise SystemExit(f"expected E_BRAND at the changed lookup\n{diagnostic}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    check_arena(engine)
    valid = list(cases())
    invalid = {
        "limit": "next\n" * 129,
        "long": "open abcdefghijklmnopq\n",
        "nonletter": "open test1\n",
        "closed": "open x\nclose x\nfail x\n",
        "duplicate": "next\nopen x\nopen x\n",
    }
    tests = [(key, text, expected(text)) for key, text in valid]
    selections = sum(answer.count("\n") for _, _, answer in tests)
    tests.extend((key, text, "invalid\n") for key, text in invalid.items())
    failed = []
    for key, text, answer in tests:
        result = subprocess.run(
            [COMPILER, "run", HERE / "main.vva", "--engine", engine, "--grant", "input", "--grant", "out"],
            input=text.encode(), stdout=subprocess.PIPE, check=True,
        )
        if result.stdout != answer.encode():
            failed.append(key)
            print(f"{engine} {key} expected {answer.encode()!r}, got {result.stdout!r}")
    if failed:
        raise SystemExit(f"{engine} mismatches in {', '.join(failed)}")
    print(f"{engine} passed {len(valid)} traces, {selections} selections, "
          f"{len(invalid)} invalid inputs, slot reuse, same-arena lookup and E_BRAND")


if __name__ == "__main__":
    main()
