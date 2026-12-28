"""Check Short Tape over typed chunks, EOF policies and a changed observer."""

import argparse
from dataclasses import dataclass, replace
import hashlib
from io import BytesIO
from itertools import product
from pathlib import Path
import re
import subprocess
import tempfile

from check import line, must_fail
from compare import HERE, run_program, wrappers
from reader import Row, bindings, check_replay, read_row, require


EXPLICIT = "explicit::observe"
IMPLICIT = "implicit::observe"
TAPE = "abcaab"
SPLIT = "ab|caab"
WITNESS = "ab|c$"
ALPHABET = "abc|$"
LEGAL = re.compile(r"\$?|[abc]+(?:\|[abc]+)*(?:\||\$)?")


@dataclass(frozen=True)
class Case:
    name: str
    right: str
    words: tuple[str, ...]
    driver: str = EXPLICIT
    left: str = "original"
    cleanup: bool = False


@dataclass(frozen=True)
class Result:
    verdict: str
    pending: int
    differences: int
    selected: Row


# Verdict, rows, pending pairs (including one-sided), differences, replay.
EXPECTED = {
    "shortest": ("refused", 1064, 880, 1, WITNESS),
    "uncut": ("accepted", 1, 0, 0, "abc$"),
    "all_cuts": ("accepted", 32, 0, 0, SPLIT + "$"),
    "early_jump": ("refused", 32, 0, 8, SPLIT + "$"),
    "no_eof": ("unknown", 32, 32, 0, SPLIT),
    "one_more": ("unknown", 32, 32, 0, SPLIT + "$"),
    "line_end": ("accepted", 32, 0, 0, SPLIT),
    "malformed": ("invalid", 2843, 0, 0, "a|$"),
}


def cases():
    legal, invalid = [], []
    for n in range(len(WITNESS) + 1):
        for letters in product(ALPHABET, repeat=n):
            word = "".join(letters)
            (legal if LEGAL.fullmatch(word) else invalid).append(word)
    invalid.append("x")
    # Insert a separator or nothing in each gap. Shortest event word first.
    cuts = [TAPE[0] + "".join(sep + b for sep, b in zip(gaps, TAPE[1:], strict=True))
            for gaps in product(("", "|"), repeat=len(TAPE) - 1)]
    opened = tuple(sorted(cuts, key=len))
    closed = tuple(w + "$" for w in opened)
    require(len(set(cuts)) == 32 and TAPE in cuts and SPLIT in cuts, "chunking inventory")
    return [
        Case("shortest", "commit", tuple(legal)),
        Case("uncut", "commit", ("abc$",)),
        Case("all_cuts", "carry", closed),
        Case("early_jump", "commit", closed),
        Case("no_eof", "carry", opened),
        Case("one_more", "extra_read", closed),
        Case("line_end", "carry", opened, IMPLICIT),
        Case("malformed", "carry", tuple(invalid)),
    ]


def expand(requests):
    # Reuse just the Short Tape section. The other common turn types require
    # their own suspended functions in the same source unit.
    program = (HERE / "programs.vva").read_text()
    tape = program[program.index("trait Tape {"):program.index("// Each finite word")]
    program = tape + (HERE / "chunks.vva").read_text()
    # The reader still expects the resolved module-qualified declaration.
    spelled = [replace(r, driver="watch") if r.driver == EXPLICIT else r for r in requests]
    return wrappers(program, spelled, "Choice", "pairs")


def oracle(case, word):
    if case.name == "malformed":
        return Row(word, ("invalid", ""), ("invalid", ""))
    if not word.endswith("$") and case.driver == EXPLICIT:
        return Row(word, None, None)
    chunks = word.removesuffix("$").split("|")
    # Search complete segmentations of the bytes, without observing cuts.
    left = line("".join(chunks), False), ""
    right = left
    if case.right == "extra_read":
        right = None
    elif (case.right == "commit" and len(chunks) > 1
          and chunks[0].endswith("ab") and chunks[1].startswith("c")):
        # With ab consumed, c cannot start any command.
        right = "error", ""
    return Row(word, left, right)


def read_matrix(stream, requests):
    results = []
    for i, case in enumerate(requests):
        pending = differences = 0
        first = unresolved = control = None
        for word in case.words:
            row = read_row(stream, i, word)
            want = oracle(case, word)
            require(row == want, f"{case.name} got {row}, wanted {want}")
            # Prefer the requested positive split for agreement or pending.
            preferred = word.removesuffix("$") == SPLIT
            if control is None or preferred or (case.name == "malformed" and word == "a|$"):
                control = row
            if not row.ready():
                pending += 1
                internal = case.name == "shortest" and len(word) < len(WITNESS)
                if (not internal or row.left != row.right) and (unresolved is None or preferred):
                    unresolved = row
            elif row.left != row.right:
                differences += 1
                if first is None:
                    first = row
        if case.name == "malformed":
            verdict, selected = "invalid", control
        elif first is not None:
            verdict, selected = "refused", first
        elif unresolved is not None:
            verdict, selected = "unknown", unresolved
        else:
            verdict, selected = "accepted", control
        summary = verdict, len(case.words), pending, differences, selected.word
        require(summary == EXPECTED[case.name], f"{case.name} unexpected {summary}")
        results.append(Result(verdict, pending, differences, selected))
    require(not stream.read(1), "unexpected matrix suffix")
    return results


def rebind(compiler, folder, requests, results):
    # Change only the import. Keep both observer declarations, the alias at
    # every call, the wrapper bodies and the replay input exactly as before.
    source = (folder / "expanded.vva").read_text()
    old = f"use {EXPLICIT} as watch;"
    require(source.count(old) == 1, "expected one observer alias")
    rebound = folder / "rebound"
    rebound.mkdir()
    (rebound / "expanded.vva").write_text(source.replace(old, f"use {IMPLICIT} as watch;"))
    subprocess.run([compiler, "ir", "expanded.vva", "-o", "expanded.vvair", "--no-opt", "--no-store"],
                   cwd=rebound, check=True)
    ir = (rebound / "expanded.vvair").read_text()
    before = (folder / "expanded.vvair").read_text()
    names = re.findall(r'^fn "([^"]+)"', before, re.M)
    old_id, new_id = names.index(EXPLICIT), names.index(IMPLICIT)
    expected, changed_calls = re.subn(rf"^(@\S+ call \d+ ){old_id} ", rf"\g<1>{new_id} ", before, flags=re.M)
    require(changed_calls == 2 * sum(c.driver == EXPLICIT for c in requests) and expected == ir,
            "rebinding changed more than the observer targets")
    print("rebound/expanded.vvair", len(ir.encode()), hashlib.sha256(ir.encode()).hexdigest(),
          f"{changed_calls} calls f{old_id} -> f{new_id}")
    fresh = [replace(case, driver=IMPLICIT) for case in requests]
    for site in bindings(ir, fresh, typed=True):
        print("rebound", site)
    for i, case in enumerate(requests):
        if case.driver == EXPLICIT:
            stale = fresh.copy()
            stale[i] = case
            must_fail(lambda: bindings(ir, stale, typed=True), f"{case.name} wrong start, join or driver")
    print("rejected each stale association for", [r.name for r in requests if r.driver == EXPLICIT])
    replay = (folder / "replay.in").read_bytes()
    for engine in ("interpreter", "native"):
        output = subprocess.check_output([compiler, "run", "expanded.vvair", "--entry", "replay",
                                          "--engine", engine, "--grant", "input", "--grant", "out",
                                          "--no-store", "--no-opt"], input=replay, cwd=rebound)
        (rebound / f"replay.{engine}").write_bytes(output)
        print(f"rebound/replay.{engine}", len(output), hashlib.sha256(output).hexdigest())
        stream = BytesIO(output)
        changed = []
        for i, (case, result) in enumerate(zip(fresh, results, strict=True)):
            word = result.selected.word
            observed = read_row(stream, i, word)
            require(observed == oracle(case, word), f"{engine} rebound replay mismatch {case.name}")
            if observed != result.selected:
                changed.append(case.name)
        require(not stream.read(1) and changed == ["no_eof"], f"{engine} unexpected rebound {changed}")
        print(engine, "rebound words with changed observations", changed)
    require((rebound / "replay.interpreter").read_bytes() == (rebound / "replay.native").read_bytes(),
            "rebound engine disagreement")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--keep", type=Path, help="new directory for input, source, IR, transcripts and ELF")
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    requests = cases()
    require([case.name for case in requests] == list(EXPECTED), "case inventory changed")
    data = "#\n".join("".join(w + "\n" for w in case.words) for case in requests).encode()
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        folder = Path(tmp).resolve()
        if args.keep:
            folder = args.keep.resolve()
            folder.mkdir(parents=True)
        results = run_program(compiler, expand(requests), folder,
                              lambda ir: bindings(ir, requests, typed=True),
                              lambda stream: read_matrix(stream, requests), data)
        # A lost boundary must invalidate even an otherwise equal replay.
        transcript = (folder / "replay.native").read_bytes()
        index = list(EXPECTED).index("all_cuts")
        uncut = transcript.replace(f"{index} {SPLIT}$\n".encode(), f"{index} {TAPE}$\n".encode(), 1)
        must_fail(lambda: check_replay(BytesIO(uncut), results), f"missing or out of order comparison {index}")
        print("rejected missing boundary in the agreeing pair")
        rebind(compiler, folder, requests, results)
    for case, result in zip(requests, results, strict=True):
        print(case.name, case.driver, result.verdict, f"rows={len(case.words)} pending={result.pending}",
              f"different={result.differences} replay={result.selected}")
    print(f"complete {len(results)}/{len(EXPECTED)} cases, {sum(len(c.words) for c in requests)} rows, "
          f"{len(results)} replays and {len(results)} rebound controls per engine, standalone replay")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"failed, incomplete verification of {len(EXPECTED)} cases and controls, {error}")
        raise
