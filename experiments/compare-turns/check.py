"""Replay all comparison requests, independent observations and refusal controls."""

import argparse
from io import BytesIO
from pathlib import Path
import re
import subprocess
import tempfile

from compare import HERE, execute, parse
from reader import bindings, check_replay, reduce_search, require


# Verdict, number of prefixes visited, number without two answers, selected word.
EXPECTED = {
    "keep_state": ("refused", 3, 1, "K"),
    "discard_state": ("accepted", 2, 1, "D"),
    "resume": ("refused", 2, 1, "R"),
    "cleanup_order": ("accepted", 3, 1, "R"),
    "wrong_cleanup": ("refused", 2, 1, "C"),
    "before_lookahead": ("accepted", 13, 0, "cc"),
    "lost_split": ("refused", 19, 0, "abc"),
    "preserved_split": ("accepted", 121, 0, "cccc"),
    "unfinished": ("unknown", 121, 121, "RRRR"),
    "late_gate": ("refused", 364, 121, "RRRRR"),
    "silent_show": ("accepted", 364, 121, "RRRRR"),
    "missing_show": ("refused", 122, 121, "....."),
}


def line(word, greedy):
    # Find complete segmentations, or commit to the longest token immediately.
    paths = [(word, [], 0)]
    while paths:
        rest, commands, position = paths.pop()
        if not rest:
            return f"[{','.join(commands)}] {position}"
        for token, next_position in [("ab", position + 10), ("bc", 0), ("a", position + 1)]:
            if rest.startswith(token):
                paths.append((rest[len(token):], commands + [token], next_position))
                if greedy:
                    break
    return "error"


def expected(driver, function, word):
    if driver == "finish_line":
        return line(word, function == "greedy"), ""
    if not word:
        return None
    if driver == "observe":
        pair = {"K": ("83", "85"), "D": ("80", "80"), "R": ("5", "3")}
        return pair[word][function == "reverse"], ""
    if driver == "audit":
        order = "21" if function == "scoped" else "12"
        return ("cut", f"38{order}9") if word == "C" else ("done", f"385{order}9")
    if len(word) < 5:
        return None
    # Fixed recording ..RRR. Ghost positions after each tick are known.
    pos = 0
    track = ""
    for key, ghost, old in zip(word, [0, 0, 1, 2, 3], [0, 0, 0, 1, 2], strict=True):
        dest = max(0, min(5, pos + {"L": -1, ".": 0, "R": 1}[key]))
        gate = {2: 1, 4: 3}.get(min(pos, dest))
        if gate is None or gate == (old if function == "late" else ghost):
            pos = dest
        if driver == "positions" and function != "quiet":
            track += f"{ghost} {pos}\n"
    return track + ("win" if pos == 5 else "loss"), ""


def oracle(request, row):
    for function, actual in [(request.left, row.left), (request.right, row.right)]:
        wanted = expected(request.driver, function, row.word)
        require(actual == wanted, f"{request.name} {function} {row.word!r} got {actual!r}, wanted {wanted!r}")


def must_fail(operation, message):
    try:
        operation()
    except ValueError as error:
        require(message in str(error), f"unexpected error {error}")
    else:
        raise ValueError(f"missing rejection for {message}")


def reader_controls(source, requests, folder):
    must_fail(lambda: parse(source + source), "repeats")
    must_fail(lambda: parse(source.replace('"DKR"', '"DD"')), "repeats")
    must_fail(lambda: parse(source + "garbage"), "invalid")
    raw = (folder / "main.native").read_bytes()
    for changed in [raw[:-1], raw.replace(b"0 D\n", b"0 R\n", 1), raw + b"!"]:
        must_fail(lambda: reduce_search(BytesIO(changed), requests),
                  "incomplete" if changed == raw[:-1] else "unexpected" if changed.endswith(b"!") else "out of order")
    print("reader rejected duplicate requests, duplicate replies, extra syntax, truncation, reordered word and suffix")


def ordinary_controls(compiler, folder):
    source = (folder / "expanded.vva").read_text()
    for name, old, new, diagnostic in [
        ("moved", "drop(k);", "k.resume(()); drop(k);",
         "24:40: E_MOVE k is uninitialized or moved on a reachable path"),
        ("contract", "fn forward<", "#[authority()]\nfn forward<",
         "9:1: E_SUSPEND a contract cannot be suspended yet"),
    ]:
        file = f"{name}.vva"
        (folder / file).write_text(source.replace(old, new, 1))
        for engine in ("interpreter", "native"):
            p = subprocess.run([compiler, "run", file, "--engine", engine, "--grant", "out",
                                "--no-opt", "--no-store"], cwd=folder, capture_output=True)
            errors = p.stderr.decode().splitlines()
            require(p.returncode == 1 and not p.stdout and len(errors) == 2
                    and errors[0] == f"{file}:{diagnostic}" and errors[1].startswith(f"{file}:1:1: E_BLOCKED "),
                    f"{engine} unexpected refusal {p.returncode} {errors}")
            print(engine, errors[0])


def redirect(compiler, folder, requests, results):
    # Both drivers type check. A numeric target change must invalidate the binding.
    ir = (folder / "expanded.vvair").read_text()
    names = re.findall(r'^fn "([^"]+)"', ir, re.M)
    before, wrapper = ir.split('fn "missing_show" ')
    old = names.index("positions")
    new = names.index("winner")
    match = re.search(rf"^(@\S+ call \d+ ){old} ", wrapper, re.M)
    require(match, "no positions call to redirect")
    changed = before + 'fn "missing_show" ' + wrapper.replace(match[0], f"{match[1]}{new} ", 1)
    (folder / "redirect.vvair").write_text(changed)
    data = (folder / "replay.in").read_bytes()
    for engine in ("interpreter", "native"):
        output = subprocess.check_output([compiler, "run", "redirect.vvair", "--engine", engine, "--entry",
                                          "replay", "--grant", "input", "--grant", "out", "--no-opt",
                                          "--no-store"], cwd=folder, input=data)
        must_fail(lambda: check_replay(BytesIO(output), results), "replay mismatch at 11")
        require(output.endswith(b"11 .....\n4 0\nloss4 0\nloss"), "wrong redirected observation")
        print(engine, f"redirected {match[0]}to f{new} admitted, loss/loss, stale replay rejected")
    must_fail(lambda: bindings(changed, requests), "missing_show wrong start, join or driver")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--keep", type=Path, help="new directory for checked IR, ELF and observation files")
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    source = (HERE / "requests.vva").read_text()
    requests = parse(source)
    require([r.name for r in requests] == list(EXPECTED), "request inventory changed")
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        folder = Path(tmp).resolve()
        if args.keep:
            folder = args.keep.resolve()
            folder.mkdir(parents=True)
        results = execute(compiler, (HERE / "programs.vva").read_text(), requests, folder, oracle)
        for request, result in zip(requests, results, strict=True):
            require((result.verdict, result.total, result.pending, result.selected.word) == EXPECTED[request.name],
                    f"{request.name} wrong result {result}")
            require(result.frontier_pending == (81 if request.name == "unfinished" else 0),
                    f"{request.name} wrong outstanding count")
        reader_controls(source, requests, folder)
        redirect(compiler, folder, requests, results)
        ordinary_controls(compiler, folder)
    total = sum(r.total for r in results)
    print(f"complete {len(results)}/{len(EXPECTED)} comparisons, {total} pairs + {len(results)} replays "
          "on each engine, standalone replay, one redirected IR and two source refusals on both routes")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"failed, incomplete verification of {len(EXPECTED)} comparisons and controls, {error}")
        raise
