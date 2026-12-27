"""Compare both Echo Gate entries against an independent batch of transcripts."""

import argparse
from itertools import product
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
DELTA = {"L": -1, "R": 1, ".": 0}
GATES = {2: 1, 4: 3}  # left endpoint -> required ghost position


def model(recording, keys, late=False):
    ghost = player = 0
    rows = []
    for echo, key in zip(recording, keys, strict=True):
        before = ghost
        ghost = min(5, max(0, ghost + DELTA[echo]))
        target = player + DELTA[key]
        gate = GATES.get(min(player, target))
        if 0 <= target <= 5 and (gate is None or gate == (before if late else ghost)):
            player = target
        rows.append(f"{ghost} {player}\n")
    rows.append("win\n" if player == 5 else "loss\n")
    return "".join(rows).encode()


def cases():
    demo = (HERE / "demo.in").read_text().splitlines()
    pairs = list(zip(demo[::2], demo[1::2], strict=True))
    if pairs != [("..RRR", "RRRRR"), ("..RRR", "RRRL."), ("...RRR", "RR.RRR")]:
        raise ValueError("missing demo case")
    if b"".join(model(*pair) for pair in pairs) != (HERE / "demo.out").read_bytes():
        raise ValueError("demo transcript differs from model")

    # RRRRR comes first so the wrong-order control has a fixed witness.
    for tape in product("RL.", repeat=5):
        yield "..RRR", "".join(tape)
    yield pairs[2]
    yield "..R..", "RRRL."          # reverse through the first open gate
    yield "..RRR.", "RRRRRL"        # leave 5 on the last tick
    yield "..RRRR", "RRRRRL"        # reverse blocked at the second gate
    yield "..RRRRRRLLLL", "RRRRRRRLLL.."  # both upper bounds and a return
    yield "LLLRRR", "LLLRRR"


INVALID = [
    b"\n\n", b"....\nRRRR\n", b".............\n.............\n",
    b"..RRR\nRRRR\n", b"..RRR\nRRRRRR\n", b"..RrR\nRRRRR\n",
    b"..RRR\nRR R.\n", b"." * 256 + b"\nRRRRR\n",
]


def run(compiler, source, engine, entry, data):
    command = [compiler, "run", source, "--engine", engine, "--entry", entry,
               "--grant", "input", "--grant", "out"]
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def check(engine, source, wrong_order):
    compiler = os.environ.get("VALVALIA_COMPILER", "target/valvalia")
    games = list(cases())
    batch = b"".join(f"{g}\n{p}\n".encode() for g, p in games)
    batch += b"".join(INVALID) + b"..RRR\r\nRRRRR\r\n..RRR"
    expected = [model(*pair, late=wrong_order) for pair in games]
    expected += [b"invalid\n"] * len(INVALID) + [expected[0], b"invalid\n"]
    entries = ("main", "direct")
    completed = 0
    scope = f"{len(games)+1} games and {len(INVALID)+1} invalid inputs each"
    try:
        for entry in entries:
            output = run(compiler, source, engine, entry, batch)
            if wrong_order:
                if output.startswith(model(*games[0])):
                    raise ValueError(f"{entry} accepted the wrong order")
                if not output.startswith(b"0 1\n0 2\n1 2\n2 3\n3 4\nloss\n"):
                    raise ValueError(f"{entry} missing predicted tick 3 block and loss")
            offset = 0
            for index, wanted in enumerate(expected):
                actual = output[offset:offset + len(wanted)]
                if actual != wanted:
                    case = games[index] if index < len(games) else f"input case {index}"
                    raise ValueError(f"{entry} {case} expected {wanted!r}, got {actual!r}")
                offset += len(wanted)
            if offset != len(output):
                raise ValueError(f"{entry} trailing output {output[offset:offset+80]!r}")
            completed += 1
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"{engine} failed, {completed}/2 entries, {scope}, {error}")
    result = "rejected late gates (tick 3 blocked, final 4 loss)" if wrong_order else "matched"
    print(f"{engine} complete, {completed}/2 entries, {scope}, {result}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--wrong-order", action="store_true")
    args = parser.parse_args()
    source = HERE / "main.vva"
    if not args.wrong_order:
        check(args.engine, source, False)
        return
    ghost = "        ghost = step(ghost, recording[tick]);\n"
    player = "        player = cross(player, moves.play(tick), ghost);\n"
    code = source.read_text()
    if code.count(ghost + player) != 1:
        raise ValueError("cannot identify the tick to swap")
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / source.name
        copy.write_text(code.replace(ghost + player, player + ghost))
        check(args.engine, copy, True)


if __name__ == "__main__":
    main()
