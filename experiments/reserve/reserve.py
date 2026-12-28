"""Advisory #[reserve] requests on a single source file. No program execution."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from reader import MAX, Answer, Unit, Unknown, advise, require


@dataclass(frozen=True)
class Request:
    name: str
    param: str
    slots: int | None


HEADER = re.compile(
    r"#\[reserve\((\w+),\s*cancel_after_each(?:,\s*slots\s*=\s*([0-9]+))?\)\]\s*"
    r"fn\s+(\w+)\(\s*\1\s*:\s*&mut\s+Pool\s*,\s*stop\s*:\s*usize\s*\)\s*\{"
)


def requests(source):
    # Intentionally small source adapter. Both the parser and the compiler
    # see the same snapshot. Inactive, nested or ambiguous requests are out.
    masked = re.sub(r'//[^\n]*|"(?:[^"\\\n]|\\.)*"', "", source)
    require(not any(token in masked for token in ('/*', '"', "'", 'macro_rules!', 'r#')),
            "outside the single-file request syntax")
    found = []
    for match in HEADER.finditer(masked):
        before = masked[:match.start()]
        require(before.count("{") == before.count("}"), "request must be at file scope")
        param, slots, name = match.groups()
        require(slots is None or int(slots) <= MAX, "claim outside usize")
        found.append(Request(name, param, None if slots is None else int(slots)))
    require(found and masked.count("#") == len(found), "missing or unsupported attribute")
    require(len({r.name for r in found}) == len(found), "ambiguous request")
    return found


def report(req, answer):
    print(f"{req.name} slots {req.slots} {answer.verdict} {answer.reason}".rstrip())
    if answer.minimum is None:
        return
    print("  minimum", answer.minimum, "held/scratch", answer.recipes)
    for p in answer.paths:
        print(f"  stop={p.stop} peak={p.peak}")
        for fail in p.failures:
            a = fail.attempt
            print(f"    cap={fail.low}..{fail.high} {a.phase} #{a.ordinal} "
                  f"{a.live}+{a.need - a.live} at {a.path} -> {fail.trap} at {fail.location}")
    for low, high, stop, failure in answer.frontier():
        print(f"  cap={low}..{high} first stop={stop}, {failure.trap}")
    if answer.minimum:
        stop, fail = answer.first(answer.minimum - 1)
        print(f"  one below fails at stop={stop}, {fail.trap}")


def analyze(source, ir, selected=None):
    claims = requests(source)
    if selected:
        claims = [req for req in claims if req.name in selected]
        require(set(selected) == {r.name for r in claims}, "missing requested alternative")
    try:
        unit = Unit(ir)
    except (Unknown, ValueError, IndexError, RecursionError, MemoryError) as err:
        return {r: Answer("unknown", str(err)) for r in claims}
    return {r: advise(unit, r.name, r.param, r.slots) for r in claims}


class Compiler:
    def __init__(self, path, directory, pace=None):
        self.command = [path.resolve()]
        if pace:
            self.command = [sys.executable, pace.resolve(), *self.command]
        self.directory = directory

    def invoke(self, *args, check=True):
        result = subprocess.run([*self.command, *args, "--no-library", "--no-store"],
                                cwd=self.directory, capture_output=True, text=True)
        if result.returncode == 75:
            raise SystemExit(75)
        if check and result.returncode:
            raise RuntimeError(result.stderr or result.stdout)
        return result

    def admit(self, stem, source):
        src, ir = stem + ".vva", stem + ".vvair"
        (self.directory / src).write_text(source)
        self.invoke("ir", src, "-o", ir)
        self.invoke("check", ir)
        return (self.directory / ir).read_text()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--pace", type=Path)
    parser.add_argument("--compare", nargs="+", metavar="FUNCTION")
    args = parser.parse_args()
    source = args.source.read_text()
    with tempfile.TemporaryDirectory() as temp:
        ir = Compiler(args.compiler, Path(temp), args.pace).admit("input", source)
        results = analyze(source, ir, args.compare)
    for req, ans in results.items():
        report(req, ans)
    if args.compare and all(a.minimum is not None for a in results.values()):
        least = min(a.minimum for a in results.values())
        print("least among supplied alternatives", least,
              *(r.name for r, a in results.items() if a.minimum == least))
    return int(any(a.verdict != "accepted" for a in results.values()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Unknown, RuntimeError, OSError, ValueError) as err:
        sys.exit(f"cannot evaluate requests: {err}")
