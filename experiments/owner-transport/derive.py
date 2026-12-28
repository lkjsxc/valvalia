"""Expand the source experiment and audit every request against the admitted result."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from reader import Claim, Reader, path
from transport import derive, parse, pattern, require


NAME = r"([a-zA-Z_][a-zA-Z_0-9]*)"
ATTRIBUTE = re.compile(rf"#\[(derive|check)_moves\(of = {NAME}, via = {NAME}\)\]")
HEADER = re.compile(rf"fn {NAME}\({NAME}: {NAME}\) -> {NAME}(;| \{{.*)")


def requests(lines):
    """Small file grammar. No expansion inside strings, macro inputs or nested items."""
    depth = 0
    found = {}
    for i, line in enumerate(lines):
        code = line.partition("//")[0].rstrip()
        require(not re.search(r"""["'!]|/\*|\*/|\bmod\b""", code),
                f"outside the plain-file subset at line {i+1}")
        if "#" in code and code != "#[authority()]":
            attr = ATTRIBUTE.fullmatch(code)
            header = HEADER.fullmatch(lines[i+1]) if i+1 < len(lines) else None
            require(depth == 0 and attr and header, f"unsupported request at line {i+1}")
            mode, operation, via = attr.groups()
            name, param, domain, result, tail = header.groups()
            require(domain == result and (mode == "derive") == (tail == ";"),
                    f"expected same-type {mode} signature at line {i+2}")
            found[i] = Claim(operation, via, name), param, mode
        depth += code.count("{") - code.count("}")
    require(found and depth == 0, "expected top-level requests")
    return found


def generate(ir, claim, param):
    _, target, _, order = derive(ir, claim.operation, claim.via)
    bindings = pattern(target, range(len(target)))
    return f" {{\n    let {bindings} = {param};\n    {pattern(target, order)}\n}}"


class Trial:
    def __init__(self, directory, compiler, pace=None):
        self.directory = directory
        self.command = [sys.executable, pace.resolve()] if pace else []
        self.command.append(compiler.resolve())

    def run(self, *args, trap=None):
        p = subprocess.run([*self.command, *args, "--no-library", "--no-store"],
                           cwd=self.directory, capture_output=True)
        if p.returncode == 75:
            raise SystemExit(75)
        if trap is not None:
            require(p.returncode == 1 and not p.stdout and p.stderr == trap,
                    f"{args}: expected {trap!r}, got {p.returncode} {p.stdout!r} {p.stderr!r}")
        elif p.returncode or p.stderr:
            raise ValueError(f"{args}: status {p.returncode}: {p.stderr.decode()}")
        return p.stdout

    def admit(self, name, data):
        file = self.directory / name
        file.write_bytes(data)
        require(not self.run("check", name) and file.read_bytes() == data,
                f"failed admission or changed bytes: {name}")
        return data

    def compile(self, stem, text):
        source = stem + ".vva"
        (self.directory / source).write_text(text, encoding="utf-8")
        return self.admit(stem + ".vvair", self.run("ir", source))

    def expand(self, sources):
        lines = "\n".join(p.read_text(encoding="utf-8") for p in sources).splitlines()
        items = requests(lines)
        self.compile("basis", "\n".join(lines[:min(items)]) + "\n")
        ir = parse(self.directory / "basis.vvair")
        claims = []
        for i, (claim, param, mode) in items.items():
            lines[i] = "#[authority()]"
            if mode == "derive":
                lines[i+1] = lines[i+1][:-1] + generate(ir, claim, param)
            claims.append(claim)
        return self.compile("expanded", "\n".join(lines) + "\n"), claims


def options():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--pace", type=Path, help="optional Python command prefix for compiler runs")
    return parser


def approvals(files):
    maps = {}
    for file in files:
        text = file.read_text(encoding="ascii")
        via = text.partition("\n")[0]
        require(re.fullmatch(NAME, via) and via not in maps, f"invalid or duplicate map: {file}")
        maps[via] = text
    return maps


def report(reader, data, claims, maps):
    answers = [(c, reader.audit(data, c, maps.get(c.via))) for c in claims]
    status = max({"accepted": 0, "refused": 1, "unknown": 2}[a.verdict] for _, a in answers)
    shown = set()
    for claim, answer in answers:
        if status and answer.verdict == "accepted":
            continue
        if answer.mapping and claim.via not in shown:
            print(claim.via, ", ".join(f"out{path(q)} <- input{path(p)}"
                                       for q, p in answer.mapping))
            shown.add(claim.via)
        print(claim.candidate, answer.verdict, answer.detail)
    return status


def main():
    parser = options()
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--map", type=Path, action="append", required=True,
                        help="approved paths, once per conversion")
    parser.add_argument("sources", type=Path, nargs="+", help="fragments in source order")
    args = parser.parse_args()
    maps = approvals(args.map)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    require(not args.out.exists(), f"choose a new directory: {args.out}")
    with tempfile.TemporaryDirectory(dir=args.out.parent) as directory:
        stage = Path(directory) / "unit"
        stage.mkdir()
        data, claims = Trial(stage, args.compiler, args.pace).expand(args.sources)
        status = report(Reader(), data, claims, maps)
        if not status:
            stage.rename(args.out)
        return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, IndexError, StopIteration, RecursionError, MemoryError) as exc:
        print(f"no evidence: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(3)
