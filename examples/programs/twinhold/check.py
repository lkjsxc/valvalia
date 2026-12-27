"""Check Twin Hold against independent counters, in one batch per version."""

import argparse
import itertools
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
COMPILER = os.environ.get("VALVALIA_COMPILER", "target/valvalia")


def trace(weights, moves, limit=2):
    counts = dict(L=0, R=0, D=0)
    for turn, (digit, action) in enumerate(zip(weights, moves), 1):
        counts[action] += 1 if action == "D" else int(digit)
        left, right = counts["L"], counts["R"]
        if counts["D"] > 1:
            result = "loss discard"
        elif max(left, right) > 6:
            result = "loss capacity"
        elif abs(left - right) > limit:
            result = "loss balance"
        elif turn == 6:
            result = f"score {left + right}"
        else:
            result = "play"
        yield f"{turn} {left} {right} {result}\n"
        if result != "play":
            return


def batch():
    demo = (HERE / "demo.in").read_text()
    cases = [("213222", moves) for moves in ("LRRLLR", "DDLLLL", "LRRLLL")]
    if demo != "".join(f"{w}\n{m}\n" for w, m in cases):
        raise ValueError("demo.in must start with the three boundary rounds")
    if (HERE / "demo.out").read_text() != "".join(row for c in cases for row in trace(*c)):
        raise ValueError("demo.out differs from the counter model")
    rounds = {("213222", "".join(m)) for m in itertools.product("LRD", repeat=6)}
    cases.extend(sorted(rounds.difference(cases)))
    if len(cases) != 729:
        raise ValueError("expected every six-move sequence exactly once")
    cases.extend([
        ("222213", "LRLRRL"),  # Capacity alone at 7,5.
        ("111111", "LDRLRL"),  # Score after a discard.
        ("311111", "RLLLLL"),  # Lose immediately on the right.
    ])
    return cases


def run(source, engine, data):
    command = [COMPILER, "run", source, "--engine", engine, "--grant", "input", "--grant", "out"]
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def compare(cases, output, limit=2):
    lines = iter(output.splitlines(keepends=True))
    turns = 0
    for weights, moves in cases:
        for row in trace(weights, moves, limit):
            got = next(lines, None)
            if got != row.encode():
                raise ValueError(f"{weights} {moves} expected {row!r}, got {got!r}")
            turns += 1
    if next(lines, None) is not None:
        raise ValueError("extra output after the last round")
    return turns


def check(engine):
    cases = batch()
    data = "".join(f"{w}\n{m}\n" for w, m in cases).encode()
    main = HERE / "main.vva"
    original = run(main, engine, data)
    turns = compare(cases, original)

    with tempfile.TemporaryDirectory() as tmp:
        changed = Path(tmp) / "main.vva"
        shutil.copy(HERE / "cargo.vva", tmp)
        source = main.read_text()
        condition = "self.left.abs_diff(self.right) > 2"
        if source.count(condition) != 1:
            raise ValueError("expected one balance test")
        changed.write_text(source.replace(condition, "self.left.abs_diff(self.right) >= 2"))
        wrong = run(changed, engine, data)
        if not original.startswith(b"1 2 0 play\n") or not wrong.startswith(b"1 2 0 loss balance\n1 "):
            raise ValueError("changed LRRLLR must lose at 2,0 on turn one")
        changed_turns = compare(cases, wrong, limit=1)

    refusal = subprocess.run([COMPILER, "check", HERE / "early_return.vva"], capture_output=True)
    diagnostic = b"early_return.vva:7:9: E_OBLIGATION cannot drop next"
    if refusal.returncode <= 0 or diagnostic not in refusal.stderr:
        raise ValueError(f"expected live crate at early return, got {refusal.stderr!r}")
    print(f"{engine} complete: {len(cases)}/732 rounds (729 exhaustive + 3 extra), "
          f"{turns} turns, changed rule {changed_turns} turns (LRRLLR lost on turn 1), "
          "early return E_OBLIGATION")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    args = parser.parse_args()
    try:
        check(args.engine)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"{args.engine} failed checking 732 rounds and controls: {error}")
